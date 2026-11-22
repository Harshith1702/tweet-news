# tweet news

Private, token-gated web app. Press Run, copy tweets, press Refresh for new ones.

## Deploy (all clicks, nothing to run)

1. github.com/new, make a **private** repo, then "uploading an existing file" and drag in everything from this folder (api, lib, public, vercel.json, requirements.txt).
2. vercel.com/new, import that repo. Leave all settings as they are.
3. Before deploying, open Environment Variables and add:
   - `APP_TOKEN` = the token you want to type to get in (long, not a single common word)
   - `GEMINI_API_KEY` = your Gemini key (a fresh one, not the one that was pasted in chat earlier)
4. Deploy, open the URL, enter the token.

Changed a variable later? Redeploy for it to take effect.

## Notes

- The token only exists in Vercel's env vars. It is not in the code, and the browser only ever gets an HttpOnly cookie.
- Tweets and the already-seen list are stored in the browser (localStorage), so each device has its own list.
- The function limit on Vercel's free plan is 60s. If a run times out, nothing is lost, just press Refresh again.
