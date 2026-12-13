# Deploy the browser app to GitHub Pages

1. In your GitHub repository, open **Settings → Pages** and choose **GitHub Actions** as the source.
2. Put the application and its workflow on the repository's default branch. A push to that branch
   triggers **Browser app and GitHub Pages**. You can also use **Actions → Browser app and GitHub Pages
   → Run workflow** and select the default branch.
3. Open the URL reported by the `github-pages` deployment. A project site normally uses
   `https://<owner>.github.io/<repository>/`.

The workflow builds with Node.js 24 from `webapp/package-lock.json`, runs Node and browser tests,
and uploads only `webapp/dist/`. Pull requests and other branches can build and test the site.
The deployment job is restricted to the default branch. Keep any environment rules for
`github-pages` compatible with that branch. [GitHub's custom Pages workflow documentation](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages)

The production build uses relative asset URLs. Keep the folder structure under `dist/` when
hosting it, including `runtime/`, `assets/`, `manifest.webmanifest` and `sw.js`.
Use HTTPS in production to enable service workers and offline mode. For a local preview, run
`npm run preview` inside `webapp/`. The browser tests use an independent static HTTP server
and a project-site subpath.

The deployment requires the owner to authorize changes to the GitHub repository and its Pages
settings.
