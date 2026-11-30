package Plugins::YouTubeMusic::ProtocolHandler;

# ytmusic://<videoId>          one song
# ytmusic://list/<path>        an album/playlist/radio (exploded into songs)
#
# Lyrion streams the song from the local helper as ADTS AAC; squeezelite plays
# AAC itself or Lyrion transcodes it (faad), exactly like any AAC radio stream.

use strict;
use base qw(Slim::Player::Protocols::HTTP);

use URI::Escape qw(uri_escape_utf8 uri_unescape);

use Slim::Utils::Cache;
use Slim::Utils::Log;
use Plugins::YouTubeMusic::Helper;

my $log   = logger('plugin.youtubemusic');
my $cache = Slim::Utils::Cache->new;

Slim::Player::ProtocolHandlers->registerHandler('ytmusic', __PACKAGE__);

sub vidFromUrl {
	my $url = shift || '';
	return $url =~ m{^ytmusic://([A-Za-z0-9_-]{6,20})(?:[.?#]|$)} ? $1 : undef;
}

# Covers through Lyrion's image proxy, as a path *without* a leading slash:
# RTI / OMS fetches art ("get_art") only for such relative paths (with a
# leading "/" it gives its default antenna picture, or nothing). Skins add
# the web root and their own size to it.
sub coverUrl {
	my $url = shift || return;
	return $url unless $url =~ /^https?:/;
	return 'imageproxy/' . uri_escape_utf8($url) . '/image.jpg';
}

sub cacheMeta {
	my ($class, $vid, $meta) = @_;
	return unless $vid && $meta;
	$cache->set("ytm_meta_$vid", $meta, '7 days');
}

sub isRemote        { 1 }
sub canDirectStream { 0 }        # Lyrion proxies the local helper stream
sub isRepeatingStream { 0 }
sub audioScrobblerSource { 'P' }
sub getFormatForURL { 'aac' }
sub formatOverride  { 'aac' }

sub new {
	my ($class, $args) = @_;

	my $song      = $args->{song};
	my $streamUrl = $song->streamUrl() || return;

	if (my $seek = $song->seekdata) {
		if (my $t = $seek->{timeOffset}) {
			$streamUrl .= ($streamUrl =~ /\?/ ? '&' : '?') . 'ss=' . int($t);
			$song->startOffset($t);
		}
	}

	main::DEBUGLOG && $log->is_debug && $log->debug("Streaming $streamUrl");

	return $class->SUPER::new({
		url     => $streamUrl,
		song    => $song,
		client  => $args->{client},
		bitrate => 128_000,
	});
}

# no scanning of the (local, generated) stream
sub scanUrl {
	my ($class, $url, $args) = @_;
	$args->{cb}->($args->{song}->currentTrack());
}

sub getNextTrack {
	my ($class, $song, $successCb, $errorCb) = @_;

	my $url = $song->currentTrack()->url;
	my $vid = vidFromUrl($url) || return $errorCb->('Not a YouTube Music song');

	$song->streamUrl(Plugins::YouTubeMusic::Helper::baseUrl() . "/stream/$vid.aac");

	if (my $meta = $cache->get("ytm_meta_$vid")) {
		$song->duration($meta->{duration}) if $meta->{duration};
	}
	$song->bitrate(128_000);

	# Find the audio URL first, so Lyrion doesn't sit on an open stream
	# (and time out) while YouTube is being asked.
	Plugins::YouTubeMusic::Helper->get("/resolve/$vid", sub {
		my $res = shift || {};
		if ($res->{ok}) {
			main::INFOLOG && $log->info("ready $vid in $res->{secs}s");
			if (my $d = $res->{duration}) {
				$song->duration($d);
				my $meta = $cache->get("ytm_meta_$vid") || {};
				if (!$meta->{duration}) {
					$meta->{duration} = $d;
					$class->cacheMeta($vid, $meta);
				}
			}
			_prefetchNext($song);
			$successCb->();
		}
		else {
			$log->warn("Can't play $vid: " . ($res->{error} || 'unknown error'));
			$errorCb->($res->{error} || 'YouTube Music: song not available');
		}
	}, undef, 120);
}

# Resolve the next two songs in the background so the change is quick.
sub _prefetchNext {
	my $song   = shift;
	my $client = $song->master || return;
	my $index  = $song->index // Slim::Player::Source::playingSongIndex($client) // 0;
	my $count  = Slim::Player::Playlist::count($client) || 0;

	my @ids;
	for my $i ($index + 1 .. $index + 2) {
		last if $i >= $count;
		my $track = Slim::Player::Playlist::song($client, $i) || next;
		my $u = ref $track ? $track->url : $track;
		my $v = vidFromUrl($u) || next;
		push @ids, $v;
	}
	Plugins::YouTubeMusic::Helper->get('/prefetch?ids=' . join(',', @ids), sub {}) if @ids;
}

sub canSeek {
	my ($class, $client, $song) = @_;
	return $song->duration ? 1 : 0;
}

sub getSeekData {
	my ($class, $client, $song, $newtime) = @_;
	return { timeOffset => $newtime };
}

sub getMetadataFor {
	my ($class, $client, $url) = @_;

	my $icon = $class->getIcon();
	my $vid  = vidFromUrl($url);

	if ($url =~ m{^ytmusic://list/}) {
		return { title => 'YouTube Music', icon => $icon, cover => $icon, type => 'YouTube Music' };
	}
	return { title => $url, icon => $icon, cover => $icon, type => 'YouTube Music' } unless $vid;

	my $meta = $cache->get("ytm_meta_$vid");

	# unknown song, or one from a list without its length (e.g. Quick picks)
	if (!$meta || !$meta->{duration}) {
		my $key = "ytm_fetching_$vid";
		if (!$cache->get($key)) {
			$cache->set($key, 1, 300);
			Plugins::YouTubeMusic::Helper->get("/meta/$vid", sub {
				my $m = shift;
				return if !$m || $m->{error};
				my $old = $cache->get("ytm_meta_$vid") || {};
				$m->{$_} = $old->{$_} for grep { $old->{$_} } qw(title artist album image);
				$class->cacheMeta($vid, $m);
				Slim::Control::Request::notifyFromArray($client, ['newmetadata']) if $client;
			});
		}
		return { title => 'YouTube Music', icon => $icon, cover => $icon, type => 'YouTube Music' } unless $meta;
	}

	if (my $song = $client && $client->playingSong) {
		$song->duration($meta->{duration}) if $meta->{duration} && $song->currentTrack->url eq $url;
	}

	return {
		title    => $meta->{title},
		artist   => $meta->{artist},
		album    => $meta->{album},
		duration => $meta->{duration},
		cover    => coverUrl($meta->{image}) || $icon,
		icon     => coverUrl($meta->{image}) || $icon,
		type     => 'AAC (YouTube Music)',
		bitrate  => '128k',
	};
}

sub getIcon {
	return Plugins::YouTubeMusic::Plugin->_pluginDataFor('icon');
}

# ytmusic://list/<path> -> songs (used for favorites of albums/playlists)
sub explodePlaylist {
	my ($class, $client, $url, $cb) = @_;

	if (my $vid = vidFromUrl($url)) {
		return $cb->([$url]);
	}

	my ($path) = $url =~ m{^ytmusic://list/(.+)$};
	return $cb->([]) unless $path;
	$path = uri_unescape($path);

	Plugins::YouTubeMusic::Helper->get('/tracks?path=' . uri_escape_utf8($path), sub {
		my $res = shift;
		my @urls;
		for my $t (@{ $res->{tracks} || [] }) {
			next unless $t->{vid};
			$class->cacheMeta($t->{vid}, $t);
			push @urls, "ytmusic://$t->{vid}";
		}
		$cb->(\@urls);
	}, undef, 90);
}

1;
