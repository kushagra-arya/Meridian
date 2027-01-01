# Deploy Meridian to Render

Create two services from the same GitHub repository. Next.js provides the public dashboard and calls FastAPI from its server. The dashboard has no sign-in screen, so only deploy data that you have permission to show to its visitors.

## Render Free

Use two **Free Web Services**. The FastAPI service restores a pinned bundle every time it starts. It accepts API calls only with the bearer token configured on the frontend server. Free services sleep when idle, have no persistent disk, and have a 512 MB memory limit. Test the selected snapshot on that plan before relying on it. [Render Free limits](https://render.com/docs/free) · [Render pricing](https://render.com/pricing)

### Backend

Prepare a reviewed **tar.gz** archive with the directories below at its root. The archive needs a matching warehouse snapshot and model registry. It should contain serving files only. Leave out environment files, writer locks, raw provider downloads, and any data that cannot be shared. Keep the archive outside Git. On Windows use `Get-FileHash -Algorithm SHA256 path-to-archive.tar.gz` to get the digest after the archive is finalized.

| Directory in archive | Contents |
| --- | --- |
| `warehouse/` | Warehouse files, including `CURRENT.json` |
| `service/` | Model registry files, including `CURRENT.json` |
| `models/` | Artifacts used by the registry |
| `coverage/`, `point_in_time/` | Optional reviewed supplemental or revision data |

Provide the archive from a private storage endpoint that can return the full file directly over HTTPS without a redirect. Use a download URL and credential that will still work on later cold starts. An expiring signed URL must be rotated before it expires. The startup process allows up to 256 MiB of compressed data and 512 MiB after extraction.

Create a **New > Web Service** with the Python runtime and choose **Free**. Leave **Root Directory** blank. Use the following settings. Keep Render's default TCP health check while setting up the service. Meridian only opens its port after verifying the data and matching registry. The HTTP `/health` endpoint requires the API token.

| Setting | Value |
| --- | --- |
| Build Command | `python -m pip install -e .` |
| Start Command | `python -m meridian.service serve --restore-bundle --host 0.0.0.0 --port "$PORT" --allowed-host "$RENDER_EXTERNAL_HOSTNAME"` |
| `PYTHON_VERSION` | `3.12.10` |
| `MERIDIAN_BUNDLE_URL` | Direct HTTPS download URL |
| `MERIDIAN_BUNDLE_SHA256` | SHA-256 digest of the archive |
| `MERIDIAN_BUNDLE_TOKEN` | Only if the storage endpoint requires a bearer token |
| `MERIDIAN_API_TOKEN` | A random token of at least 32 characters using letters, digits, hyphens, or underscores |

### Frontend and verification

Create a **New > Web Service** with the Node runtime and choose **Free**. Use the [frontend build and start commands](#3-create-the-frontend) below. Set `NODE_VERSION=26.13.1`. Set `MERIDIAN_API_URL` to the backend's **public HTTPS URL** and set `MERIDIAN_API_TOKEN` to the same value as the backend. Both variables are server-only. Render supplies the frontend's public origin.

First check that the direct backend URL with `/api/v1/status` appended returns **401** without credentials. Then check that the frontend URL with `/research/status` appended returns **200** and contains the expected snapshot ID. Open `/dashboard` and verify the charts. Repeat after a cold start and check the Render deployment logs and memory usage. If the backend exceeds the Free instance's memory, reduce the approved snapshot and retest before choosing a paid instance.

## Paid setup with a private backend

Pick the **same Render region and workspace** for both services. The backend stays on Render's private network. [Render private networking](https://render.com/docs/private-network)

## 1. Create the backend

In Render, select **New > Private Service**, connect your GitHub repository, and enter these settings. [FastAPI on Render](https://render.com/docs/deploy-fastapi)

| Setting | Value |
| --- | --- |
| Name | `meridian-api` |
| Branch | `main` |
| Runtime | Python 3 |
| Root Directory | Leave blank |
| Build Command | `python -m pip install -e .` |
| Start Command | `python -m meridian.service serve --host 0.0.0.0 --port 10000 --allowed-host "${MERIDIAN_API_HOST:-localhost}"` |

Set `PYTHON_VERSION` to `3.12.10`. Use a paid instance. Under **Disks**, add a persistent disk mounted at `/opt/render/project/src/data`. If you add the disk after creating the service, wait for the redeploy. Leave the health check at its default until the data is in place. [Render persistent disks](https://render.com/docs/disks)

Open the backend's **Connect > Internal** tab. If the address is `meridian-api-abc1:10000`, add `MERIDIAN_API_HOST=meridian-api-abc1` under **Environment**. Use the hostname Render actually shows you, without the port. Keep the full address for the frontend.

## 2. Put the verified data on the backend disk

From the local repo, copy the approved serving files in `data/warehouse`, `data/service`, and `data/models`. Preserve the directories, including their current-pointer files. Copy the relevant `data/coverage` and `data/point_in_time` files if you need supplemental coverage and revision history. Use a matching snapshot and model registry. Transfer the files privately, without adding them or your `.env` to Git. [Render disk file transfer](https://render.com/docs/disks) · [Render SSH setup](https://render.com/docs/ssh)

For example, after setting up Render SSH access, open **Command Prompt** in the local repo. Create an archive in your temporary folder and send it over the SSH connection. Include only directories you have approved for hosting. Replace `USER@SSH_HOST` with the destination shown under the backend's **Connect > SSH** tab.

```cmd
tar.exe -czf "%TEMP%\meridian-serving.tar.gz" -C data warehouse service models coverage point_in_time
ssh USER@SSH_HOST "tar -xzf - -C /opt/render/project/src/data" < "%TEMP%\meridian-serving.tar.gz"
```

Restart the backend after the copy completes. In the Render backend **Shell**, run `curl -f http://127.0.0.1:10000/health` to check that it can read the snapshot.

## 3. Create the frontend

Select **New > Web Service** and connect the same GitHub repository. [Next.js on Render](https://render.com/docs/deploy-nextjs-app)

| Setting | Value |
| --- | --- |
| Name | `meridian-web` |
| Branch | `main` |
| Runtime | Node |
| Root Directory | `frontend` |
| Build Command | `npm ci --include=dev && npm run build` |
| Start Command | `npx --no-install next start --hostname 0.0.0.0 --port "$PORT"` |

Under **Environment**, add `NODE_VERSION=26.13.1` and `MERIDIAN_API_URL=http://meridian-api-abc1:10000`. Replace the example with the backend's full internal address. Render supplies the frontend's public HTTPS address.

## 4. Check the deployment

Open the frontend's Render URL and go to `/research/status`. Confirm that it returns JSON with snapshot information. Then open `/dashboard` and check that a chart loads. If you see a 503, check that the backend is live, both services are in the same region, and the frontend's API URL matches the backend's internal address. If the backend logs a missing snapshot, check that the disk has `data/warehouse/CURRENT.json` at the expected path.
