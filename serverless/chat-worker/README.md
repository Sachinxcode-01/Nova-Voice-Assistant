# Nova website chat backend (Cloudflare Worker)

This small Worker keeps your Gemini API key on the server. The website calls the Worker, and the Worker calls Google Gemini.

## What you need

1. A **Google Gemini API key** from [Google AI Studio](https://aistudio.google.com/app/apikey). The free tier is enough for a small site.
2. A free **Cloudflare** account.
3. Node.js 18+ on your computer (for the `wrangler` CLI).

## Deploy

```bash
cd serverless/chat-worker
npx wrangler login
npx wrangler secret put GEMINI_API_KEY
npx wrangler deploy
```

`wrangler deploy` prints your Worker URL, for example:

```text
https://nova-chat.<your-subdomain>.workers.dev
```

## Connect the website

Set the Worker URL as a build variable for the landing site:

- Local dev: create `landing/.env` with `VITE_CHAT_API_URL=https://nova-chat.<your-subdomain>.workers.dev`
- GitHub Pages: open the repo on GitHub, go to **Settings > Secrets and variables > Actions > Variables**, and add a variable named `VITE_CHAT_API_URL` with the Worker URL.

The deploy workflow passes this variable to `npm run build`. If the variable is missing, the site chat falls back to the built-in keyword answers.

## Notes

- `ALLOWED_ORIGINS` in `wrangler.toml` limits which sites can call the Worker. Add your own domain if you use one.
- The Worker allows 20 requests per minute per IP address.
- To change the model, edit `GEMINI_MODEL` in `wrangler.toml`.
- Test the Worker:

```bash
curl -X POST "https://nova-chat.<your-subdomain>.workers.dev" \
  -H "Content-Type: application/json" \
  -H "Origin: https://sachinxcode-01.github.io" \
  -d '{"messages":[{"role":"user","content":"How do I install Nova?"}]}'
```
