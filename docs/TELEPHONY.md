# Telephony

## What the app can and cannot do

| Capability | Reality on Android |
| --- | --- |
| See incoming call, allow/reject | `CallScreeningService` + `ROLE_CALL_SCREENING` |
| Read call log | `READ_CALL_LOG` runtime permission |
| Answer a call programmatically | Not allowed for third-party apps |
| Access cellular call audio | Not allowed (no `CAPTURE_AUDIO_OUTPUT`) |
| Enable carrier forwarding | A carrier setting (`*004*number#`-style codes differ per operator) |

Consequences, and how RobinX respects them:

- AI answering is **forwarding-based**. The app can reject-to-forward, the carrier does the
  transfer, and the AI answers the RobinX cloud number.
- The app never sends USSD/MMI codes. It tells you the operator-specific codes to dial yourself.
- The app never claims a transfer happened. `takeover_state` stays `requested` until the provider
  confirms `bridged`.

## Providers

`TELEPHONY_PROVIDER` selects an adapter implementing `integrations/telephony/base.py`:

| Value | Adapter | Requirements |
| --- | --- | --- |
| `sandbox` | in-memory, no PSTN | none (default) |
| `exotel` | Exotel Voice API v1 + media stream | account SID, API key/token, caller ID, KYC |
| `knowlarity` | Knowlarity outbound/inbound API | enterprise id, API key, caller ID |
| `sip` | SIP trunk via provider media stream | trunk credentials, public media endpoint |

Each adapter exposes: `place_call`, `hangup`, `bridge`, `parse_webhook`, `supported_features`.
`bridge` returns `unsupported` where the provider has no bridging API — the app surfaces that
instead of pretending.

### Webhook security

Providers sign webhooks; RobinX requires `TELEPHONY_WEBHOOK_SECRET` and verifies the HMAC over the
raw body (`X-Robinx-Signature` or provider-specific header). Unsigned or mismatched requests get
401 and create no records. Replayed provider call IDs are idempotent (one `Call` row per
`provider_call_id`).

### Media format

- Exotel/Knowlarity: 8 kHz 16-bit mono PCM in provider-specific frames (base64 `media.payload`).
- Gateway resamples to 16 kHz for Gemini input and 24 kHz → provider rate for output.
- Frames are processed in order; the gateway buffers 20 ms of audio and drops stale frames rather
  than letting latency grow.

## Number provisioning checklist (owner action)

1. Buy a virtual number with **inbound + outbound** and **media streaming** enabled.
2. Complete KYC (India: company/individual docs, address proof).
3. For commercial outbound, register DLT headers/templates with your operator.
4. Point the provider's voice webhook at `https://<api-host>/api/v1/telephony/webhook`.
5. Put credentials in Secret Manager (`EXOTEL_*`, `KNOWLARITY_*`, `SIP_*`), never in the app.
6. On your phone, enable conditional forwarding (busy / no answer / unreachable) to that number,
   then confirm it in the app so screening may use `forward`.

## Cost expectations (India, indicative)

- Virtual number rental: ₹200–₹1,000 / month.
- Inbound: ₹0.30–₹1.50 / minute; outbound similar plus termination.
- Gemini Live audio: billed per audio token; a 2-minute call is typically a few rupees.

Confirm current tariffs with the provider; RobinX does not estimate bills.
