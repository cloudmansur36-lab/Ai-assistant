# Google Play launch checklist

## Before you can upload

- [ ] Play Console account (one-time $25) with identity verification.
- [ ] Upload keystore created and backed up (losing it blocks updates):
      `keytool -genkeypair -v -keystore upload.jks -alias robinx -keyalg RSA -keysize 2048 -validity 10000`
- [ ] Keystore values available to CI/local as `ROBINX_KEYSTORE_PATH`, `ROBINX_KEYSTORE_PASSWORD`,
      `ROBINX_KEY_ALIAS`, `ROBINX_KEY_PASSWORD` (never committed).
- [ ] `applicationId` `ai.robinx.app` matches the Play listing.
- [ ] `./gradlew :app:bundleRelease` produces `app-release.aab` with a version code above the
      previous upload.

## Store listing assets you must supply

- [ ] App name (30 chars), short description (80), full description (4000).
- [ ] 512×512 icon, 1024×500 feature graphic, at least 2 phone screenshots.
- [ ] Privacy policy URL (public) — required because the app handles contacts, call log and
      personal data.
- [ ] Data safety form: collected = phone number, contacts (on-device), call log, app activity;
      encrypted in transit; deletable in-app (Privacy → Delete all my data).
- [ ] Content rating questionnaire.
- [ ] Target audience: adults; not designed for children.

## Policy points that apply to this app

- [ ] **Call log / contacts**: declare `READ_CALL_LOG` and `READ_CONTACTS` use; Play restricts
      call-log access to apps whose core function needs it (caller ID / screening). Keep the
      in-app disclosure and the privacy policy explicit, and answer the permissions declaration
      form in Console.
- [ ] **Default phone handler / screening role**: do not request `ROLE_CALL_SCREENING` at first
      launch; the onboarding screen explains why it is needed and links to system settings.
- [ ] **Recording**: recording is off by default and requires consent; if enabled, the disclosure
      must be visible in the listing and the in-app privacy screen.
- [ ] **AI disclosure**: the assistant identifies itself as automated at the start of every call.
      Keep this text in the listing ("AI answers calls for you").
- [ ] **Payments**: digital subscriptions must use Google Play Billing. The current in-app
      purchase path is manual/Razorpay for web; do not advertise a Play purchase path until Play
      Billing is implemented. For a personal single-owner app, you can distribute as an internal
      or closed test instead of production.
- [ ] **No misleading claims**: the listing must not say the app answers calls directly on the
      device; it screens on-device and answers via call forwarding.

## Testing tracks

1. Internal testing (up to 100 testers, fastest review) — verify screening role, forwarding,
   notifications and sign-in on a real device.
2. Closed testing (required 12 testers × 14 days for new personal developer accounts) — collect
   the feedback Play requires.
3. Production rollout — staged 10% → 50% → 100%, watching crash-free rate in Play Console.

## Known device caveats to test

- Xiaomi/Redmi, Oppo/Realme, Vivo, Samsung: battery optimisations can stop the screening
  service; the app shows OEM-specific instructions instead of assuming it works.
- Dual-SIM devices: screening applies to both SIMs; verify the call log entry uses the right SIM.
- Android 13+: notification permission must be requested before FCM messages can appear.
