# Deploy Meridian to Render

Create two services from the same GitHub repository. FastAPI stays on Render's private network. Next.js provides the public dashboard and calls FastAPI from its server. Pick the **same Render region and workspace** for both services. The dashboard has no sign-in screen, so only deploy data that you have permission to show to its visitors. [Render private networking](https://render.com/docs/private-network)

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
