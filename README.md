# Kindle weather dashboard

Renders a 1072x1448 greyscale PNG (Kindle Paperwhite 4) from Open-Meteo every hour (at :40, ready for the Kindle at :00)
via GitHub Actions and publishes it to GitHub Pages at:

    https://<your-username>.github.io/<repo-name>/dash.png

## Setup
1. Create a new public GitHub repo and push this folder to it.
2. Repo Settings > Pages > Source: **GitHub Actions**.
3. Actions tab > "Render dashboard" > **Run workflow** once to publish the first image.
4. Location lives in `location.json`. The Kindle updates it automatically (IP geolocation via ipinfo.io,
   sent as a `repository_dispatch` event). Edit the file by hand to pin a location.

## Local preview
    pip install pillow
    python dashboard.py            # live data
    python dashboard.py --sample   # offline sample data
