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
sub prefs { ($prefs, qw(port)) }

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
			$callback->($client, $params, $class->SUPER::handler($client, $params), @args);
		}, undef, 10);
	};

	if ($params->{ytm_signin} && $params->{ytm_headers}) {
		Plugins::YouTubeMusic::Helper->post('/auth', { headers => $params->{ytm_headers} }, sub {
			my $r = shift;
			$params->{ytm_message} = $r->{ok} ? 'PLUGIN_YOUTUBEMUSIC_SIGNED_IN' : undef;
			$params->{warning} = $r->{ok} ? '' : 'YouTube Music: ' . ($r->{error} || 'error');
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

1;
