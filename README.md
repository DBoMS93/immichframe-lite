# ImmichFrame Lite

A lightweight, self-hosted digital photo frame for older Android tablets. It serves a simple ES5 slideshow page, while a small Docker service handles Immich, optional weather, and optional Navidrome requests. The tablet downloads one photo at a time and can play music locally through its browser.

This is an independent project and is not affiliated with Immich or Navidrome.

## Project and license

The project is maintained by `DBoMS93`, who publishes the official releases and decides which features and fixes are included. Users can personalize the documented settings for their own digital photo frame in the supplied Compose file; editing the application source is not required for normal setup. Official releases are the releases published by `DBoMS93` in the project's GitHub repository. Forks are not official releases.

This repository is source-available under the [ImmichFrame Lite Personal Use License](LICENSE), not an OSI-approved open-source license. It permits users to install and configure the software for their own digital photo frame. It does not grant permission to modify the application source or redistribute copies. Contact the copyright holder for other permissions. Public GitHub repositories can be viewed and forked under GitHub's terms; a fork is not an official release.

The project is provided as-is, without warranty. The license applies only to original project materials; third-party software and services retain their own licenses and terms.

## AI disclosure

AI tools assisted with development and documentation. `DBoMS93` maintains the project and publishes its official releases.

## Features

- Random image slideshow from Immich, with a crossfade between photos
- Photo date, EXIF location, and containing album when available
- Optional include/exclude album filters
- Configurable display language for weekdays, dates, weather, and interface messages
- Server clock and optional OpenWeatherMap temperature and icon
- Optional Navidrome player with previous, play/pause, next, cover art, and a random queue
- Legacy-friendly HTML, CSS, and JavaScript for old Android WebViews

## Requirements

- Docker Engine with Docker Compose v2
- An Immich server and a read-only API key
- Optional: an OpenWeatherMap API key for weather
- Optional: Navidrome with a user account allowed to stream music

## Quick start

1. Copy `compose.user.yaml` to the Docker host as `compose.yaml`.
2. In `compose.yaml`, set `IMMICH_URL` and `IMMICH_API_KEY`. Use an address reachable from the container, without a trailing `/api`.
3. If Immich is in a separate Docker stack, connect both containers to a shared Docker network or use the Immich host's LAN address. `localhost` refers to this container.
4. Start the service; Docker will pull the published image from GitHub Container Registry:

   ```sh
   docker compose up -d
   ```

5. Open `http://SERVER_IP:8090` on the tablet using any browser compatible with your device and the features you enable. For Android 4.4 tablets, Fully Kiosk Browser v1.44 is recommended.

## Demo

View the [ImmichFrame Lite visual demo](https://dboms93.github.io/immichframe-lite/). It uses sample NASA imagery and sample weather/music details; it does not connect to an Immich server or stream audio. Enable GitHub Pages for the repository from the `main` branch and `/docs` folder to publish the page. Image sources and credits are listed in [`docs/IMAGE-CREDITS.md`](docs/IMAGE-CREDITS.md).

## Configuration

For the published image, all settings are in the `environment` section of `compose.yaml`. Recreate the container after changing settings with `docker compose up -d`.

| Variable | Required | Purpose |
| --- | --- | --- |
| `IMMICH_URL` | Yes | Immich base URL reachable by the container |
| `IMMICH_API_KEY` | Yes | Immich API key with asset read access |
| `SLIDE_SECONDS` | No | Seconds per photo; defaults to `30` |
| `TZ` | No | Container time zone; defaults to `Europe/Rome` |
| `DISPLAY_LANGUAGE` | No | Display language: `en` (default) or `it`; controls weekdays, date format, weather, and interface messages |
| `ENABLE_MUSIC` | No | `true` shows the Navidrome player; `false` hides it |
| `NAVIDROME_URL` | For music | Navidrome base URL reachable by the container |
| `NAVIDROME_USER` | For music | Navidrome username |
| `NAVIDROME_PASSWORD` | For music | Navidrome password |
| `WEATHER_API_KEY` | For weather | OpenWeatherMap API key |
| `WEATHER_LAT` / `WEATHER_LON` | For weather | Latitude and longitude for the weather location |
| `INCLUDE_ALBUM_IDS` | No | Comma-separated Immich album UUIDs to include |
| `EXCLUDE_ALBUM_IDS` | No | Comma-separated Immich album UUIDs to exclude |

When `INCLUDE_ALBUM_IDS` is set, only photos in those albums are eligible. Exclusions are also applied when both lists are set. The exclude filter needs the modern Immich search API. Album UUIDs are visible in the album URL in Immich.

Set `DISPLAY_LANGUAGE` to `en` or `it` in `compose.yaml`, then recreate the container. English uses the `MM/DD/YYYY` date format; Italian uses `DD/MM/YYYY`. Photo locations, album names, and music metadata are shown as stored in Immich or Navidrome.

The Navidrome player is off unless `ENABLE_MUSIC=true` and all three `NAVIDROME_*` settings are present. It loads a random queue of 50 songs at page startup. Audio plays on the tablet; the server proxies the stream so Navidrome credentials stay server-side.

## Security notes

- The local `compose.yaml` contains Immich, weather, and possibly Navidrome credentials. Keep it private and never commit a filled-in copy.
- The provided `compose.user.yaml` contains placeholders only. Source-based development uses `.env`, which is excluded from Git and the Docker build context.
- The web app has no user login. Keep port `8090` on a trusted LAN; do not expose it directly to the Internet.
- Use a dedicated Navidrome account with streaming access.

## Troubleshooting

- Container logs: `docker compose logs -f immichframe-lite`
- No photos: verify the Immich URL, API key permissions, and container network reachability.
- No weather: verify the API key and coordinates in the `environment` section of `compose.yaml`.
- No music: verify `ENABLE_MUSIC=true`, the `NAVIDROME_*` values, Navidrome reachability, and that the account can stream.

## Developing from source

The repository's `docker-compose.yml` builds the image locally. Copy `.env.example` to `.env`, configure the required Immich values, then run `docker compose up -d --build`. This setup is intended for the maintainer; users can run the published image with `compose.user.yaml` without copying the application source files.

## Support the project

If you find ImmichFrame Lite useful, you can support its continued development on [Buy Me a Coffee](https://buymeacoffee.com/dboms93). Support is entirely optional.

## Publishing an official release

Create and publish a GitHub Release with a version tag such as `v1.0.0`. The workflow in `.github/workflows/publish-container.yml` builds the image for `amd64` and `arm64`, then publishes both `latest` and the release tag to `ghcr.io/dboms93/immichframe-lite`. When the package is first created, change its visibility to **Public** in GitHub Packages so users can pull it without signing in.
