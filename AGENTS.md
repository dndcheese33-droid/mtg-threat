# Web releases

After changing `web/`, run `./.venv312/Scripts/python.exe src/stamp_web_version.py` before updating `COMMIT_MSG.txt`. The iTyrant tab title and page header display the same build ID. Run the script with `--check` to verify the stamp without writing.

After verifying a web build, commit the release changes and push to GitHub `main` to trigger Cloudflare production deployment. Check the Cloudflare build result before reporting the release as live.
