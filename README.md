## moddedbalatro

This is an offline copy of the Balatro Mod Manager and web game from truffled.lol.
All credit goes to bog.

Open release 1.0.0 and download `Single-File.html` in a browser to run the bundled copy offline. It includes
the site assets, game files, and cached API responses. Mod downloads need an
internet connection and use the GitHub REST API for repository files; the
installer does not use GitHub Raw or a CDN. GitHub's unauthenticated API rate
limits may apply. To rebuild the file from the downloaded files and API cache,
run `python compile.py`.
