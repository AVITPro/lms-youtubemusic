package Plugins::YouTubeMusic::Helper;

# Starts, bootstraps and watches the Python helper (helper/ytmhelper.py).
#
# First start: downloads a standalone Python (python-build-standalone) for
# this CPU into <cachedir>/YouTubeMusic/python, unpacks it with tar in the
# background, then starts the helper which installs yt-dlp/ytmusicapi and a
# Node.js runtime by itself. Lyrion is never blocked while this happens.

use strict;

use Config;
use File::Path qw(mkpath rmtree);
use File::Spec::Functions qw(catdir catfile);
use JSON::XS::VersionOneAndTwo;
use POSIX ();
use Proc::Background;
use URI::Escape qw(uri_escape_utf8);

use Slim::Networking::SimpleAsyncHTTP;
use Slim::Utils::Log;
use Slim::Utils::Prefs;
use Slim::Utils::Timers;

my $log   = logger('plugin.youtubemusic');
my $prefs = preferences('plugin.youtubemusic');

my ($proc, $tarProc, $pluginDir, $status, $restarts, $lastStart);
$status = 'stopped';

sub dataDir   { catdir(preferences('server')->get('cachedir'), 'YouTubeMusic') }
sub pythonBin { catfile(dataDir(), 'python', 'bin', 'python3') }
sub port      { $prefs->get('port') || 9723 }
sub baseUrl   { 'http://127.0.0.1:' . port() }
sub status    { $status }
sub logFile   { catfile((Slim::Utils::OSDetect::dirsFor('log'))[0], 'youtubemusic-helper.log') }

sub init {
	my ($class, $dir) = @_;
	$pluginDir = $dir;
	mkpath(dataDir()) unless -d dataDir();
	$class->start();
	Slim::Utils::Timers::setTimer($class, time() + 30, \&_watchdog);
}

sub shutdown {
	Slim::Utils::Timers::killTimers(__PACKAGE__, \&_watchdog);
	if ($proc && $proc->alive) {
		main::INFOLOG && $log->info('Stopping helper');
		$proc->die;
	}
	$proc = undef;
}

sub start {
	my $class = shift;

	return if $proc && $proc->alive;

	if (!-x pythonBin()) {
		$class->_installPython();
		return;
	}

	my @cmd = (
		pythonBin(), catfile($pluginDir, 'helper', 'ytmhelper.py'),
		'--port', port(),
		'--data', dataDir(),
		'--lang', lc(preferences('server')->get('language') || 'EN'),
		'--log', logFile(),
	);
	push @cmd, '-v' if $log->is_debug;

	main::INFOLOG && $log->info('Starting helper: ' . join(' ', @cmd));
	$lastStart = time();
	$proc = Proc::Background->new({ die_upon_destroy => 1 }, @cmd);
	$status = $proc ? 'running' : 'failed to start';
}

sub restart {
	my $class = shift;
	$class->shutdown;
	$class->start;
	Slim::Utils::Timers::setTimer($class, time() + 30, \&_watchdog);
}

sub _watchdog {
	my $class = shift;

	if ($status eq 'running' && !($proc && $proc->alive)) {
		# exit code 3 = helper restarted itself after an update
		$restarts++;
		my $delay = $restarts > 5 ? 60 : 2;
		$log->warn("Helper is not running - restarting in ${delay}s (restart #$restarts)");
		$status = 'restarting';
		Slim::Utils::Timers::setTimer($class, time() + $delay, sub { $class->start });
	}
	$restarts = 0 if $proc && $proc->alive && $lastStart && time() - $lastStart > 600;

	Slim::Utils::Timers::setTimer($class, time() + 15, \&_watchdog);
}

# ------------------------------------------------------------------ Python
sub _pbsTriple {
	my $arch = $Config{archname} || '';
	my $m = (POSIX::uname())[4] || '';
	return 'aarch64-unknown-linux-gnu'      if $m =~ /aarch64|arm64/i && $arch !~ /gnueabi/;
	return 'armv7-unknown-linux-gnueabihf'  if $m =~ /armv7|armv8|aarch64/i || $arch =~ /arm.*gnueabihf/;
	return 'x86_64-unknown-linux-gnu'       if $m =~ /x86_64|amd64/i;
	return 'i686-unknown-linux-gnu'         if $m =~ /i[3-6]86/;
	return '';
}

sub _installPython {
	my $class = shift;

	return if $status =~ /^(downloading|unpacking)/;

	my $triple = _pbsTriple();
	if (!$triple || main::ISWINDOWS || main::ISMAC) {
		$status = 'unsupported platform (' . ($Config{archname} || '?') . ')';
		$log->error("YouTube Music: $status");
		return;
	}

	$status = 'downloading Python';
	main::INFOLOG && $log->info("Looking up Python build for $triple");

	Slim::Networking::SimpleAsyncHTTP->new(
		sub {
			my $http = shift;
			my $rel = eval { decode_json($http->content) } || {};
			my ($asset) = grep {
				$_->{name} =~ /^cpython-3\.12\.\d+\+\d+-\Q$triple\E-install_only_stripped\.tar\.gz$/
			} @{ $rel->{assets} || [] };
			($asset) = grep {
				$_->{name} =~ /^cpython-3\.1[1-3]\.\d+\+\d+-\Q$triple\E-install_only(_stripped)?\.tar\.gz$/
			} @{ $rel->{assets} || [] } unless $asset;

			if (!$asset) {
				$status = "no Python build found for $triple";
				$log->error($status);
				return;
			}
			$class->_downloadPython($asset->{browser_download_url});
		},
		sub {
			my ($http, $error) = @_;
			$status = "Python lookup failed: $error";
			$log->error($status);
			Slim::Utils::Timers::setTimer($class, time() + 300, sub { $status = 'stopped'; $class->_installPython });
		},
		{ timeout => 60 },
	)->get('https://api.github.com/repos/astral-sh/python-build-standalone/releases/latest',
		'User-Agent' => 'LMS-YouTubeMusic-Plugin', 'Accept' => 'application/vnd.github+json');
}

sub _downloadPython {
	my ($class, $url) = @_;

	my $file = catfile(dataDir(), 'python.tar.gz');
	main::INFOLOG && $log->info("Downloading $url");

	Slim::Networking::SimpleAsyncHTTP->new(
		sub {
			$status = 'unpacking Python';
			rmtree(catdir(dataDir(), 'python'));
			$tarProc = Proc::Background->new('tar', '-xzf', $file, '-C', dataDir());
			Slim::Utils::Timers::setTimer($class, time() + 2, \&_waitTar, $file);
		},
		sub {
			my ($http, $error) = @_;
			$status = "Python download failed: $error";
			$log->error($status);
			unlink $file;
			Slim::Utils::Timers::setTimer($class, time() + 300, sub { $status = 'stopped'; $class->_installPython });
		},
		{ timeout => 600, saveAs => $file, maxRedirect => 5 },
	)->get($url, 'User-Agent' => 'LMS-YouTubeMusic-Plugin');
}

sub _waitTar {
	my ($class, $file) = @_;

	if ($tarProc && $tarProc->alive) {
		Slim::Utils::Timers::setTimer($class, time() + 2, \&_waitTar, $file);
		return;
	}
	unlink $file;
	$tarProc = undef;

	if (-x pythonBin()) {
		main::INFOLOG && $log->info('Python installed');
		$status = 'stopped';
		$class->start;
	}
	else {
		$status = 'Python could not be unpacked (is tar available?)';
		$log->error($status);
	}
}

# ------------------------------------------------------------- HTTP calls
sub get {
	my ($class, $path, $cb, $ecb, $timeout) = @_;
	Slim::Networking::SimpleAsyncHTTP->new(
		sub { $cb->(_decode(shift)) },
		sub {
			my ($http, $error) = @_;
			$log->warn("Helper GET $path failed: $error");
			($ecb || $cb)->({ error => $error });
		},
		{ timeout => $timeout || 45 },
	)->get(baseUrl() . $path);
}

sub post {
	my ($class, $path, $form, $cb) = @_;
	my $body = join('&', map { uri_escape_utf8($_) . '=' . uri_escape_utf8($form->{$_} // '') } keys %$form);
	Slim::Networking::SimpleAsyncHTTP->new(
		sub { $cb->(_decode(shift)) },
		sub { my ($http, $error) = @_; $cb->({ ok => 0, error => $error }) },
		{ timeout => 60 },
	)->post(baseUrl() . $path, 'Content-Type' => 'application/x-www-form-urlencoded', $body);
}

sub _decode {
	my $http = shift;
	my $data = eval { decode_json($http->content) };
	return $data || { error => 'invalid response from helper' };
}

1;
