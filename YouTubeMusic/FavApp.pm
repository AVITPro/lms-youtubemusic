package Plugins::YouTubeMusic::FavApp;

# Lyrion's Favorites also as an app (/service/favapp in RTI / OMS) with its
# own icon (a heart with a note), so RTI's Home page can show Favorites with
# a proper icon - the built-in Home entry always uses the folder icon of
# "My Music". Same favorites, same order; nothing is copied or changed.

use strict;
use base qw(Slim::Plugin::OPMLBased);

use Slim::Utils::Log;
use Slim::Utils::Strings qw(cstring);

my $log = logger('plugin.youtubemusic');

use constant ICON => 'plugins/YouTubeMusic/html/images/favorites_icon.png';

sub init {
	my $class = shift;
	$class->SUPER::initPlugin(
		feed   => \&handleFeed,
		tag    => 'favapp',
		menu   => 'apps',
		is_app => 1,
		weight => 7,
	);
	main::INFOLOG && $log->info("Favorites app entry added");
}

sub getDisplayName { 'PLUGIN_YOUTUBEMUSIC_FAV_APP' }

sub _pluginDataFor {
	my ($class, $key) = @_;
	return undef if $key eq 'id';
	return ICON if $key eq 'icon';
	return Plugins::YouTubeMusic::Plugin->_pluginDataFor($key);
}

sub handleFeed {
	my ($client, $cb) = @_;
	my $feed = eval {
		require Slim::Plugin::Favorites::OpmlFavorites;
		Slim::Plugin::Favorites::OpmlFavorites->new($client)->xmlbrowser;
	};
	if (!$feed) {
		$log->warn("Favorites not available: $@");
		return $cb->({ items => [{ type => 'text', name => cstring($client, 'PLUGIN_YOUTUBEMUSIC_FAV_MISSING') }] });
	}
	$cb->($feed);
}

1;
