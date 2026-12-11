# Whisker 0.19.0

December 11, 2026

- Added macOS (Apple Silicon) desktop builds alongside Windows (`x64`) with prebuilt installers on GitHub Releases.
- Added automatic wireless updates: Whisker checks GitHub Releases in the background, pre-downloads new versions quietly, and shows an **Update now** button in the title bar (plus a manual **Check for updates** button in Settings).
- Saved Gemini API keys now use macOS Keychain on Mac and DPAPI encrypted storage on Windows.
- Transcribe links from YouTube, TikTok, Instagram, Facebook, X, Twitch, or any other `yt-dlp`-supported site, plus playlists and local audio/video files.
