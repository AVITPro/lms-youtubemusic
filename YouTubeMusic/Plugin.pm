package Plugins::YouTubeMusic::Plugin;

# YouTube Music for Lyrion / Logitech Media Server 8.x - works on 32-bit ARM
# (e.g. RTI MS-3 / Fusion Research streamers), 64-bit ARM and x86 Linux.
#
# Menu: Search, Liked songs, your playlists/albums/artists, history and
# recommendations. Sign-in on the plugin's settings page.

use strict;
use base qw(Slim::Plugin::OPMLBased);

use File::Spec::Functions qw(catfile);
use URI::Escape qw(uri_escape_utf8);

use Slim::Networking::SimpleAsyncHTTP;
use Slim::Web::Pages;
use Slim::Utils::Log;
use Slim::Utils::Prefs;
use Slim::Utils::Strings qw(string cstring);

use Plugins::YouTubeMusic::Helper;
use Plugins::YouTubeMusic::ProtocolHandler;

my $log = Slim::Utils::Log->addLogCategory({
	category     => 'plugin.youtubemusic',
	defaultLevel => 'INFO',
	description  => 'PLUGIN_YOUTUBEMUSIC',
});

my $prefs = preferences('plugin.youtubemusic');
$prefs->init({ port => 9723, menu => 'radios', npsize => 300, listsize => 212, allcovers => 1, difmapp => 1, homeicons => 1, favapp => 0 });

my $pluginDir;

sub initPlugin {
	my $class = shift;

	$pluginDir = $class->_pluginDataFor('basedir');

	Plugins::YouTubeMusic::Helper->init($pluginDir);

	$class->SUPER::initPlugin(
		feed   => \&handleFeed,
		tag    => 'ytmusic',
		# 'radios' = under Internet Radio (where RTI / OMS finds it, like DI.FM)
		# 'apps'   = under My Apps
		menu   => ($prefs->get('menu') eq 'apps' ? 'apps' : 'radios'),
		is_app => ($prefs->get('menu') eq 'apps' ? 1 : 0),
		weight => 5,
	);

	_guardTouchToPlay();
	_rtiCoversForAll() if $prefs->get('allcovers');

	if ($prefs->get('homeicons')) {
		# Optional: Favorites as an app with a heart icon (off by default -
		# RTI's built-in Favorites keeps "Delete Favorite" working) ...
		if ($prefs->get('favapp')) {
			require Plugins::YouTubeMusic::FavApp;
			Plugins::YouTubeMusic::FavApp->init;
		}
		# ... and a proper icon for "Internet Radio": OMS/RTI shows Lyrion's
		# html/images/radio.png for it, so serve our picture under that name.
		Slim::Web::Pages->addRawFunction($_, \&_radioIcon) for ('/html/images/radio.png', 'html/images/radio.png');
	}

	if ($prefs->get('difmapp')) {
		require Plugins::YouTubeMusic::DIApp;
		Plugins::YouTubeMusic::DIApp->init;
	}

	# covers for RTI / OMS (see ProtocolHandler::coverUrl)
	Slim::Web::Pages->addRawFunction($_, \&Plugins::YouTubeMusic::ProtocolHandler::coverHandler) for ('/ytmcover', 'ytmcover');

	if (main::WEBUI) {
		require Plugins::YouTubeMusic::Settings;
		Plugins::YouTubeMusic::Settings->new;
	}
}

# Lyrion 8.5 can die inside XMLBrowser::_defeatDestructiveTouchToPlay when a
# player is "playing" but has no current song yet (e.g. while a stream is
# starting). The browse request then never answers, and RTI / OMS falls back
# to odd behaviour (one song, repeated). Make that check safe.
sub _guardTouchToPlay {
	require Slim::Control::XMLBrowser;
	my $orig = Slim::Control::XMLBrowser->can('_defeatDestructiveTouchToPlay') || return;
	no warnings 'redefine';
	*Slim::Control::XMLBrowser::_defeatDestructiveTouchToPlay = sub {
		my @args = @_;
		my $res = eval { $orig->(@args) };
		if ($@) {
			main::INFOLOG && $log->info("touch-to-play check failed, using default: $@");
			return 0;
		}
		return $res;
	};
}

# List covers. The web pages get the original picture (skins resize it).
# RTI / OMS and other remote controls get a local, already sized PNG through
# Lyrion's image proxy: a relative path (what OMS's get_art loads), square
# and padded (RTI shows images unscaled, so a 4:3 video thumbnail is not
# cropped).
sub _img {
	my ($url, $web) = @_;
	return $url if !$url || $web || $url !~ /^https?:/;
	return Plugins::YouTubeMusic::ProtocolHandler::coverUrl($url, $prefs->get('listsize') || 212);
}

# Let Lyrion fetch and resize the covers of a list right away, so they are
# already in its image cache when RTI asks for them row by row.
sub _prewarmImages {
	my $items = shift;
	my $port  = preferences('server')->get('httpport') || 9000;
	my $n     = 0;
	for my $item (@$items) {
		my $img = $item->{image} || next;
		next unless $img =~ m{^ytmcover\?};
		last if ++$n > 30;
		Slim::Networking::SimpleAsyncHTTP->new(sub {}, sub {}, { timeout => 30 })
			->get("http://127.0.0.1:$port/$img");
	}
}

# Other services (Spotify/Spotty, DI.FM, Qobuz...) hand Lyrion https cover
# URLs, which Lyrion turns into "/imageproxy/<long %-escaped URL>/image.png"
# for remote controls - RTI / OMS can't show those (antenna picture or
# nothing). Give the CLI / JSON-RPC answers (what OMS reads) the same short
# "ytmcover?..." cover links that YouTube Music uses. The web pages
# (Slim::Web::XMLBrowser) are not affected.
sub _rtiCoversForAll {
	no warnings 'redefine';
	require Slim::Control::XMLBrowser;
	require Slim::Control::Queries;
	for my $pkg (qw(Slim::Control::XMLBrowser Slim::Control::Queries)) {
		my $orig = $pkg->can('proxiedImage') || next;
		my $pref = $pkg eq 'Slim::Control::Queries' ? 'npsize' : 'listsize';
		no strict 'refs';
		*{"${pkg}::proxiedImage"} = sub {
			my ($url, $force) = @_;
			if (!$force && $url && $url =~ m{^https?://}i && $url !~ m{^https?://(?:127\.0\.0\.1|localhost)[:/]}i) {
				return Plugins::YouTubeMusic::ProtocolHandler::coverUrl($url, $prefs->get($pref));
			}
			return $orig->(@_);
		};
	}
	main::INFOLOG && $log->info("RTI-friendly covers enabled for all services");
}

my $radioIcon;
sub _radioIcon {
	my ($httpClient, $response) = @_;
	$radioIcon //= do {
		my $file = catfile($pluginDir, 'HTML', 'EN', 'plugins', 'YouTubeMusic', 'html', 'images', 'radio_icon.png');
		my $data = '';
		if (open(my $fh, '<:raw', $file)) { local $/; $data = <$fh>; close $fh; }
		$data;
	};
	return unless $httpClient->connected;
	$response->code(length $radioIcon ? 200 : 404);
	$response->content_type('image/png');
	$response->header('Cache-Control' => 'max-age=86400');
	$response->header('Connection' => 'close');
	$response->content_length(length $radioIcon);
	$response->content($radioIcon);
	$httpClient->send_response($response);
	Slim::Web::HTTP::closeHTTPSocket($httpClient);
}

sub shutdownPlugin {
	Plugins::YouTubeMusic::Helper->shutdown;
}

sub getDisplayName { 'PLUGIN_YOUTUBEMUSIC' }

sub handleFeed {
	my ($client, $cb, $args, $pt) = @_;

	my $path   = ($pt && $pt->{path}) // '';
	my $search = $args->{search} // '';

	my $url = '/browse?path=' . uri_escape_utf8($path);
	$url .= '&search=' . uri_escape_utf8($search) if length $search;

	Plugins::YouTubeMusic::Helper->get($url, sub {
		my $res = shift;

		if ($res->{error}) {
			my $status = Plugins::YouTubeMusic::Helper->status;
			return $cb->({ items => [{
				type => 'text',
				name => $status eq 'running'
					? cstring($client, 'PLUGIN_YOUTUBEMUSIC_ERROR') . " ($res->{error})"
					: cstring($client, 'PLUGIN_YOUTUBEMUSIC_STARTING') . " ($status)",
			}] });
		}

		my $web   = $args && $args->{isWeb};
		my @items = map { _item($_, $web) } @{ $res->{items} || [] };
		$cb->({ items => \@items, title => $res->{title} });
		_prewarmImages(\@items) unless $web;
	}, undef, 60);
}

sub _item {
	my ($i, $web) = @_;
	my $type = $i->{type} || 'text';

	if ($type eq 'audio') {
		my $url = 'ytmusic://' . $i->{vid};
		Plugins::YouTubeMusic::ProtocolHandler->cacheMeta($i->{vid}, {
			title => $i->{title}, artist => $i->{artist}, album => $i->{album},
			image => $i->{image}, duration => $i->{duration},
		});
		return {
			type      => 'audio',
			name      => $i->{name},
			line1     => $i->{name},
			line2     => $i->{line2},
			url       => $url,
			play      => $url,
			image     => _img($i->{image}, $web),
			duration  => $i->{duration},
			on_select => 'play',
			playall   => 1,
		};
	}

	if ($type eq 'search') {
		return {
			type        => 'search',
			name        => $i->{name},
			url         => \&handleFeed,
			passthrough => [{ path => $i->{path} }],
		};
	}

	if ($type eq 'playlist' || $type eq 'link') {
		my $item = {
			type        => $type eq 'playlist' ? 'playlist' : 'link',
			name        => $i->{name},
			url         => \&handleFeed,
			passthrough => [{ path => $i->{path} }],
			image       => _img($i->{image}, $web) || __PACKAGE__->_pluginDataFor('icon'),
		};
		if ($type eq 'playlist') {
			# lets Lyrion (and RTI) store albums/playlists as favorites
			$item->{favorites_url}   = 'ytmusic://list/' . uri_escape_utf8($i->{path});
			$item->{favorites_type}  = 'audio';
			$item->{favorites_title} = $i->{name};
		}
		return $item;
	}

	return { type => 'text', name => $i->{name} };
}

1;
