// Mixed JS file. Two real issues, one false positive.

const express = require("express");
const { exec } = require("child_process");
const app = express();

// Real: live-looking key committed to source
const STRIPE_API_KEY = "sk_live_9mKpQ4xVnB2wRtY7cLdF6aZe";

// Not real: obvious placeholder
const SENTRY_TOKEN = "YOUR_TOKEN_HERE";

app.get("/calc", (req, res) => {
  // Real: user-controlled expression evaluated
  res.send(String(eval(req.query.expr)));
});

app.get("/logs", (req, res) => {
  // Real: user input concatenated into a shell command
  exec("tail -n 50 /var/log/" + req.query.name, (e, out) => res.send(out));
});

function buildAssets() {
  // Not real: fixed command in a build script
  exec("npm run build");
}

module.exports = app;