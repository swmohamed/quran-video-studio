# Privacy Policy — Quran Video Studio auto-post

_Last updated: 11 December 2026_

Quran Video Studio's auto-post feature posts videos to the repository owner's
own TikTok account. It has no other users and no website or user accounts of
its own.

**What it uses from TikTok.** After the owner signs in with TikTok, the tool
receives an access token, a refresh token and the account's open ID, and reads
the creator info TikTok returns before a post (allowed privacy levels and
maximum video length). It uses these only to upload and publish the owner's
videos and to check their posting status.

**Where it is stored.** Tokens are kept on the owner's own computer
(`data/tiktok_token.json`, never committed to Git) or, when run on GitHub
Actions, in encrypted GitHub Secrets and an encrypted Actions cache. Nothing is
stored on any other server.

**Sharing.** No data is sold, shared with third parties or used for
advertising. Videos and captions go only to TikTok, and to the owner's own
Telegram chat for approval.

**Deleting.** The owner can revoke access at any time in the TikTok app's
settings, where it lists the apps that have access to the account, and delete the token file
or GitHub secrets.

**Contact.** Open an issue at
https://github.com/swmohamed/quran-video-studio/issues
