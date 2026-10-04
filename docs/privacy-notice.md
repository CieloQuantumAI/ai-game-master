# Privacy notice template (room sign)

Print this (or your adapted version of it) and post it where guests check in, before they enter
a room with Holmes. **This is a starting template, not legal advice** — have it reviewed against
your own jurisdiction's privacy/recording-consent laws before relying on it; requirements vary by
state/country and can depend on whether you consider this an "recording" under local wiretap or
two-party-consent statutes. See `docs/handoff-checklist.md` for this as an explicit pre-launch
action item.

---

## 🎙️ About "Holmes," Your AI Game Master

This room features an AI character who listens and responds to your voice in real time to guide
you through the game.

**What happens to your voice:**
- Your speech is sent securely to our voice-AI service provider to be converted to text and
  understood, and a reply is generated and spoken back to you — all in real time, while you play.
- **We do not record or store your raw audio.** Once your speech has been processed into a
  response, the audio itself is discarded.
- [ ] *If your installation has `TRANSCRIPTS_ENABLED=true`, keep this bullet; otherwise delete it:*
  A text transcript of what you say to Holmes (not audio) may be kept for up to
  **`TRANSCRIPT_RETENTION_DAYS`** days to help us improve the game and resolve any issues with your
  visit, then automatically deleted.
- Your conversation with Holmes is not used for advertising and is not shared outside of
  operating and improving this attraction.

**Who "Holmes" is:** Holmes is an original fictional character brought to life by AI — not a
recording of a real actor, and not a real person. Everything Holmes says is generated live.

**Children:** This experience is designed to be family-friendly. Holmes is built to stay warm,
playful, and appropriate for guests of all ages.

**Questions or requests:** If you'd like more detail on how your voice data is handled, or wish
to ask about your transcript (if enabled) being deleted, please ask a staff member or contact:

> `[ YOUR BUSINESS NAME / CONTACT EMAIL OR PHONE — fill in before printing ]`

---

### Notes for the room owner (delete before printing)

- Replace the bracketed contact line above.
- Confirm your actual `TRANSCRIPTS_ENABLED` / `TRANSCRIPT_RETENTION_DAYS` values (see
  `.env.local`) match what this sign says, and keep the sign in sync if you change them.
- If your local law requires *explicit, affirmative* consent before processing voice audio (common
  in two-party-consent jurisdictions), a sign alone may not be sufficient — consider also having
  staff obtain a verbal or written acknowledgment at check-in, and/or a clearly visible "by
  entering, you consent to voice interaction with our AI character" statement at the point of
  booking, not just inside the room. Confirm the right approach for your jurisdiction with
  counsel.
- This system does not perform any biometric voiceprint identification or facial recognition --
  if you add such a feature later, this notice (and your legal review) will need updating.
