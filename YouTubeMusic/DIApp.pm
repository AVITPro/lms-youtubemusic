package Plugins::YouTubeMusic::DIApp;

# DI.FM also as an app ("My Apps" / /service/difmapp in RTI / OMS).
#
# The RTI MS-3's Custom Home only takes the top level categories and apps,
# and DI.FM registers itself as a radio. This adds an app entry that shows
# exactly the DI.FM plugin's own menu (same login, same channels), so DI.FM
# can be put on RTI's Home page. Nothing in the DI.FM plugin is changed.

use strict;
use base qw(Slim::Plugin::OPMLBased);

use Slim::Formats::XML;
use Slim::Utils::PluginManager;
use Slim::Utils::Log;
use Slim::Utils::Strings qw(cstring);

my $log = logger('plugin.youtubemusic');

sub init {
	my $class = shift;

	$class->SUPER::initPlugin(
		feed   => \&handleFeed,
		tag    => 'difmapp',
		menu   => 'apps',
		is_app => 1,
		weight => 6,
	);
	main::INFOLOG && $log->info("DI.FM app entry added");
}

sub getDisplayName { 'PLUGIN_YOUTUBEMUSIC_DIFM_APP' }

# Use the DI.FM plugin's own icon. Lyrion reads the icon when the menus
# are built, which can be before the DI.FM plugin is found - so fall back
# to its usual icon path rather than ours.
use constant DI_ICON => 'plugins/DIfm/html/icon.png';

sub _pluginDataFor {
	my ($class, $key) = @_;
	return undef if $key eq 'id';      # keep its own identity in menus
	if (my $di = diPlugin(1)) {
		my $v = $di->_pluginDataFor($key);
		return $v if defined $v;
	}
	return DI_ICON if $key eq 'icon';
	return Plugins::YouTubeMusic::Plugin->_pluginDataFor($key);
}

# The loaded DI.FM plugin: the enabled plugin whose menu tag is 'di'
# (or, failing that, one whose module name looks like DI.FM).
my $diClass;
sub diPlugin {
	my $quiet = shift;
	return $diClass if $diClass;
	my @mods = grep { $_ ne 'Plugins::YouTubeMusic::Plugin' }
	           eval { Slim::Utils::PluginManager->enabledPlugins };
	my ($byTag) = grep { my $m = $_; my $t = eval { $m->can('tag') && $m->tag }; defined $t && $t eq 'di' } @mods;
	my ($byName) = grep { /(?:^|::)(?:DI|DIfm|DIFM|DigitallyImported|DigitallyImportedFM)(?:::|$)/i && $_->can('feed') } @mods;
	$diClass = $byTag || $byName;
	if (!$diClass && !$quiet) {
		$log->warn("DI.FM plugin not found among: " . join(', ', @mods));
	}
	return $diClass;
}

sub handleFeed {
	my ($client, $cb, $args, @pt) = @_;

	my $di   = diPlugin();
	my $feed = $di && eval { $di->feed($client) };

	if (ref $feed eq 'CODE') {
		return $feed->($client, $cb, $args, @pt);
	}
	if ($feed && !ref $feed) {
		return Slim::Formats::XML->getFeedAsync(
			sub { $cb->(shift) },
			sub { $cb->({ items => [{ type => 'text', name => 'DI.FM: ' . (shift // 'error') }] }) },
			{ client => $client, url => $feed, timeout => 35 },
		);
	}
	if (ref $feed eq 'HASH') {
		return $cb->($feed);
	}

	$cb->({ items => [{ type => 'text', name => cstring($client, 'PLUGIN_YOUTUBEMUSIC_DIFM_MISSING') }] });
}

1;
