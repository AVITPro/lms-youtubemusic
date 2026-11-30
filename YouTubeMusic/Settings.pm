package Plugins::YouTubeMusic::Settings;

use strict;
use base qw(Slim::Web::Settings);

use Slim::Utils::Log;
use Slim::Utils::Prefs;
use Plugins::YouTubeMusic::Helper;

my $log   = logger('plugin.youtubemusic');
my $prefs = preferences('plugin.youtubemusic');

sub name { Slim::Web::HTTP::CSRF->protectName('PLUGIN_YOUTUBEMUSIC') }
sub page { Slim::Web::HTTP::CSRF->protectURI('plugins/YouTubeMusic/settings/basic.html') }
sub prefs { ($prefs, qw(port menu npsize listsize allcovers difmapp homeicons)) }

sub handler {
	my ($class, $client, $params, $callback, @args) = @_;

	my $render = sub {
		Plugins::YouTubeMusic::Helper->get('/health', sub {
			my $h = shift;
			$params->{ytm_health} = $h;
			$params->{ytm_status} = $h->{error} && !$h->{ok}
				? Plugins::YouTubeMusic::Helper->status
				: ($h->{bootstrap} || Plugins::YouTubeMusic::Helper->status);
			$params->{ytm_log} = Plugins::YouTubeMusic::Helper::logFile();
			$params->{ytm_logtail} = _tail($params->{ytm_log}, 25);
			$callback->($client, $params, $class->SUPER::handler($client, $params), @args);
		}, undef, 10);
	};

	# Sign in whenever something was pasted - Lyrion's settings form does not
	# always tell us which button was pressed.
	if (($params->{ytm_headers} // '') =~ /\S/) {
		main::INFOLOG && $log->info('Signing in to YouTube Music (' . length($params->{ytm_headers}) . ' chars pasted)');
		Plugins::YouTubeMusic::Helper->post('/auth', { headers => $params->{ytm_headers} }, sub {
			my $r = shift;
			if ($r->{ok}) {
				$params->{ytm_message} = 'PLUGIN_YOUTUBEMUSIC_SIGNED_IN';
			}
			else {
				$params->{ytm_error} = $r->{error} || 'unknown error';
				$log->warn("YouTube Music sign-in failed: $params->{ytm_error}");
			}
			$render->();
		});
		return;
	}
	if ($params->{ytm_signout}) {
		Plugins::YouTubeMusic::Helper->post('/logout', {}, sub { $render->() });
		return;
	}
	if ($params->{ytm_update}) {
		Plugins::YouTubeMusic::Helper->post('/update', {}, sub {
			$params->{ytm_message} = 'PLUGIN_YOUTUBEMUSIC_UPDATING';
			$render->();
		});
		return;
	}
	if ($params->{ytm_restart}) {
		Plugins::YouTubeMusic::Helper->restart;
	}

	$render->();
	return;
}

sub _tail {
	my ($file, $n) = @_;
	open(my $fh, '<', $file) or return '';
	my @lines = <$fh>;
	close $fh;
	@lines = @lines[-$n .. -1] if @lines > $n;
	return join('', @lines);
}

1;
