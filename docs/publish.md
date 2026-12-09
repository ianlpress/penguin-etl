# Publishing the image to the GitHub Container Registry

Notes for myself on how the image at `ghcr.io/ianlpress/penguin-etl:0.1.0` was published (same as Lab 09, Step 5).

1. Log in with a personal access token (classic) with the `write:packages` scope. Skip if already logged in from Lab 09.

   ```bash
   read -s CR_PAT
   echo "$CR_PAT" | docker login ghcr.io -u ianlpress --password-stdin
   ```

2. Build for both Mac (arm64) and EC2 (amd64) and push, in one step:

   ```bash
   docker buildx build --platform linux/amd64,linux/arm64 -t ghcr.io/ianlpress/penguin-etl:0.1.0 --push .
   ```

3. On GitHub: profile → **Packages** → `penguin-etl` → **Package settings** → **Change visibility** → **Public**, so anyone can pull it without logging in.

4. Check that it runs with no local image:

   ```bash
   docker logout ghcr.io
   docker run --rm -v "$(pwd)/output:/app/output" ghcr.io/ianlpress/penguin-etl:0.1.0
   ```

For a new version, bump the tag (`0.1.1`) instead of pushing over `0.1.0`.
