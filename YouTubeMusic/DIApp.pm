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

# use the DI.FM plugin's own icon
sub _pluginDataFor {
	my ($class, $key) = @_;
	return undef if $key eq 'id';      # keep its own identity in menus
	if (my $di = diPlugin()) {
		my $v = $di->_pluginDataFor($key);
		return $v if defined $v;
	}
	return Plugins::YouTubeMusic::Plugin->_pluginDataFor($key);
}

# The loaded DI.FM plugin: the OPMLBased plugin with tag 'di'.
my $diClass;
sub diPlugin {
	return $diClass if $diClass;
	for my $file (keys %INC) {
		next unless $file =~ m{^Plugins/(\w+)/Plugin\.pm$};
		my $pkg = "Plugins::$1::Plugin";
		next if $pkg eq 'Plugins::YouTubeMusic::Plugin';
		my $tag = eval { $pkg->can('tag') && $pkg->tag };
		if (defined $tag && $tag eq 'di') {
			$diClass = $pkg;
			last;
		}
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
