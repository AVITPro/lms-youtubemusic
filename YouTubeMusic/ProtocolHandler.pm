package Plugins::YouTubeMusic::ProtocolHandler;

# ytmusic://<videoId>          one song
# ytmusic://list/<path>        an album/playlist/radio (exploded into songs)
#
# Lyrion streams the song from the local helper as ADTS AAC; squeezelite plays
# AAC itself or Lyrion transcodes it (faad), exactly like any AAC radio stream.

use strict;
use base qw(Slim::Player::Protocols::HTTP);

use URI::Escape qw(uri_escape_utf8 uri_unescape);

use Digest::MD5 ();

use Slim::Networking::SimpleAsyncHTTP;
use Slim::Utils::Cache;
use Slim::Utils::Prefs;
use Slim::Utils::Log;
use Plugins::YouTubeMusic::Helper;

my $log   = logger('plugin.youtubemusic');
my $cache = Slim::Utils::Cache->new;
my $prefs = preferences('plugin.youtubemusic');

Slim::Player::ProtocolHandlers->registerHandler('ytmusic', __PACKAGE__);

sub vidFromUrl {
	my $url = shift || '';
	return $url =~ m{^ytmusic://([A-Za-z0-9_-]{6,20})(?:[.?#]|$)} ? $1 : undef;
}

# Covers for RTI / OMS: a short, plain path ("ytmcover?k=<key>&s=<size>",
# no leading slash, no %-escapes). The long imageproxy paths with
# %-escaped Google URLs come out empty (or as OMS's antenna picture) in
# RTI item lists, though OMS itself serves them fine. The handler below
# answers with a square PNG of the requested size, made by Lyrion's image
# proxy from the original picture.
sub coverUrl {
	my ($url, $size) = @_;
	return $url unless $url && $url =~ /^https?:/;
	$size = 300 unless ($size // "") =~ /^\d{2,4}$/;
	my $k = substr(Digest::MD5::md5_hex($url), 0, 16);
	$cache->set("ytm_img_$k", $url, '30 days') unless ($cache->get("ytm_img_$k") // '') eq $url;
	return "ytmcover?k=$k&s=$size";
}

sub imageproxyPath {
	my ($url, $size) = @_;
	return 'imageproxy/' . uri_escape_utf8($url) . "/image_${size}x${size}_p.png";
}

sub coverHandler {
	my ($httpClient, $response) = @_;

	my %q    = $response->request->uri->query_form;
	my $k    = ($q{k} // '') =~ /^([0-9a-f]{16})$/ ? $1 : '';
	my $size = ($q{s} // '') =~ /^(\d{2,4})$/ ? $1 : 300;
	my $url  = $k ? $cache->get("ytm_img_$k") : undef;

	my $send = sub {
		my ($code, $type, $body) = @_;
		return unless $httpClient->connected;
		$response->code($code);
		$response->content_type($type);
		$response->header('Cache-Control' => 'max-age=86400') if $code == 200;
		$response->header('Connection' => 'close');
		$response->content_length(length $body);
		$response->content($body);
		$httpClient->send_response($response);
		Slim::Web::HTTP::closeHTTPSocket($httpClient);
	};

	return $send->(404, 'text/plain', 'not found') unless $url;

	my $port = Slim::Utils::Prefs::preferences('server')->get('httpport') || 9000;
	Slim::Networking::SimpleAsyncHTTP->new(
		sub {
			my $http = shift;
			my $type = $http->headers->content_type || 'image/png';
			$send->(200, $type, $http->content);
		},
		sub { $send->(404, 'text/plain', 'no cover') },
		{ timeout => 30 },
	)->get("http://127.0.0.1:$port/" . imageproxyPath($url, $size));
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
		cover    => coverUrl($meta->{image}, $prefs->get('npsize') || 300) || $icon,
		icon     => coverUrl($meta->{image}, $prefs->get('npsize') || 300) || $icon,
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
