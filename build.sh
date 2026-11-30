#!/bin/bash
# Build the Lyrion plugin zip + repo.xml.  Usage: ./build.sh <github-user> <repo>
set -euo pipefail
USER_=${1:?github user}; REPO=${2:?repo}
cd "$(dirname "$0")"
VER=$(sed -n 's:.*<version>\(.*\)</version>.*:\1:p' YouTubeMusic/install.xml)
mkdir -p dist
ZIP=dist/YouTubeMusic-$VER.zip
rm -f "$ZIP"
(cd YouTubeMusic && find . -name __pycache__ -prune -o -type f -print | sed 's|^\./||' | sort | zip -q -X "../$ZIP" -@)
SHA=$(sha1sum "$ZIP" | cut -d' ' -f1)
URL="https://raw.githubusercontent.com/$USER_/$REPO/main/$ZIP"
cat > repo.xml <<XML
<?xml version="1.0"?>
<extensions>
	<details>
		<title lang="EN">YouTube Music for Lyrion (AVITPro)</title>
	</details>
	<plugins>
		<plugin name="YouTubeMusic" version="$VER" minTarget="8.0" maxTarget="*">
			<title lang="EN">YouTube Music</title>
			<desc lang="EN">Browse, search and play YouTube Music incl. liked songs, playlists and albums. Linux (ARM 32/64-bit, x86).</desc>
			<desc lang="SV">Bläddra, sök och spela YouTube Music inkl. gillade låtar, spellistor och album. Linux (ARM 32/64-bit, x86).</desc>
			<creator>AVITPro</creator>
			<email>-</email>
			<category>musicservices</category>
			<url>$URL</url>
			<sha>$SHA</sha>
			<link>https://github.com/$USER_/$REPO</link>
		</plugin>
	</plugins>
</extensions>
XML
echo "Built $ZIP (sha1 $SHA)"
echo "Repository URL for Lyrion: https://raw.githubusercontent.com/$USER_/$REPO/main/repo.xml"
