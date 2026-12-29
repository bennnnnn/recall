"""Hosted privacy policy (App Store / Play Console privacy URL).

Every claim here is checked against the code: the external services in
``app/gateways/``, what the phone sends (``apps/mobile/lib/deviceLocation.ts``,
Sentry, push), and the retention facts in SECURITY.md. Change the text together
with the code it describes, and bump ``LEGAL_EFFECTIVE_DATE``.
"""

# Legal prose is one paragraph or bullet per line.
# ruff: noqa: E501

from __future__ import annotations

from app.content.legal import LEGAL_EFFECTIVE_DATE, contact_markdown

_PRIVACY_POLICY_MD = """# Privacy Policy

**Effective date: {effective_date}**

This policy explains what Raylem collects, who receives it, how long it is kept, and how you control it. Raylem is a learning app that also helps with questions, writing, plans and to-dos, and it answers with outside AI models: to answer you, parts of your data must be sent to the outside AI and search services named below. Nothing is sent to them until you agree. In the phone app, the sign-in page says this next to its sign-in buttons, and signing in is your agreement; the web app asks after you sign in.

## What We Collect

- **Account information**: Your email address and how you sign in: Google, Apple, or an email and a password. Google and Apple also share your name, and Google your profile picture. Raylem keeps a password only as a hash, a one-way scramble that can't be read back.
- **Profile and settings**: What you add in Settings, such as a display name or photo, age, country, job, custom instructions, language, time zone and preferences.
- **Conversations**: Messages you send, responses from the AI, chat titles, summaries of long chats, and your thumbs-up/thumbs-down feedback. Live talk turns are saved as text in the chat; the audio itself is not stored.
- **Learned facts**: Information Raylem saves to personalize your experience (preferences, projects, facts you share). You can see, edit or delete each fact Raylem uses on the Memory screen, or turn memory off; a fact Raylem has set aside and no longer uses is in your data export, and is erased when you clear its page, reset memory or delete your account. Health, money, legal and similar private facts are saved and used only if you ask Raylem to remember one, or turn on Include sensitive topics in Settings → Memory (off unless you turn it on).
- **Reminders**: To-dos and reminders you create or confirm.
- **Shared links**: When you share a chat as a link, a copy of that chat as it was then: its title, your messages and Raylem's replies, and your app language. Photos and files are not copied (the copy only marks where one was), and nothing else about you is in it.
- **Files and photos**: Images and documents you attach, AI images you create, the text read from them, and numeric search indexes (embeddings) of your messages, memory and files that let Raylem find relevant context.
- **Scanned problems**: A photo you take or pick in the scanner is attached to the chat and kept like any other photo. On the Math, Physics and Chemistry tabs, Raylem's server reads the problem from it to solve it, and the text read from it is saved with your message; a photo from the Other tab is only attached, and is read like any photo you send.
- **Location (optional)**: Off until you turn on Use my location (Settings → Data controls), or allow location when you ask a nearby question, which turns that setting on. Your phone's operating system (Apple or Google) turns the position into a place name, and Raylem saves that city, region and country; it never saves your coordinates. For a nearby or "where am I" question, the phone also sends its precise coordinates with that one message (or, when no place name is found, in place of one).
- **Device and session data**: The device name or model and platform of each signed-in session (listed in Settings → Security), your time zone, and, if you allow notifications, a push notification token with an id for this app install.
- **Usage data**: Token and feature counts for daily quota tracking and a limited set of product events such as paywall views, purchase outcomes, notification permission results and how quickly replies start. Product events do not include prompts, message text, search queries, or attachment names.
- **Purchases**: Your plan and subscription status, from RevenueCat. Apple or Google handle payment; Raylem never sees your card details.

## How We Use Your Data

- To provide personalized AI responses based on what you've shared, using your recent messages, relevant memory, files and earlier chats.
- To write chat titles, save memory, suggest follow-up questions and keep your reminders.
- To improve response quality via thumbs-up/thumbs-down feedback.
- To enforce daily usage limits and prevent abuse.
- To send your reminders and, now and then, a notification that an answer is ready or a suggestion to pick up a chat or a lesson (push notifications; each kind can be turned off in Settings), a welcome email, purchase receipts and the codes you ask for to set a new password. When someone asks for a code for an address no Raylem account uses, that address gets an email saying so when a code is asked for, at most about ten an hour. We keep only short-lived code records and rate-limit counters under a keyed hash of the address.
- To understand product reliability, feature adoption, and subscription conversion, and to fix crashes and errors.

We do not sell your personal data and do not use it for advertising.

## AI Processing and Other Services That Receive Your Data

- **AI model providers, through OpenRouter**: Your messages, recent chat history, relevant saved memory and reminders, profile details that help the answer (your name and, when relevant, email address, age, country, job, custom instructions, time zone and location), photos and files you attach with the text read from them, photos you scan in the scanner (math, physics and chemistry), and web search results. OpenRouter forwards each request to a company that runs the chosen model: the model's maker (currently Anthropic, OpenAI, DeepSeek, Alibaba's Qwen, Z.ai, Tencent, Perplexity, Black Forest Labs for AI images, Google's Gemini for writing down speech, and hexgrad's Kokoro for replies played aloud) or another hosting provider OpenRouter works with. Background work uses the same route: chat titles, memory, follow-up questions, reading photos and scanned PDFs, and the search indexes described above. Every request Raylem sends through OpenRouter, voice and images included, asks it to use only providers that do not train on your data or keep it beyond handling the request (OpenRouter's "no data collection" routing); a provider may still keep it for a short time to prevent abuse, under its own terms.
- **Listen and live talk replies, through OpenRouter**: When you tap Listen on a reply in English, Spanish, French, Hindi or Portuguese, or live talk answers you in one of them, the reply's text goes through OpenRouter to a company that hosts hexgrad's Kokoro voice model (currently DeepInfra or Together), which turns it into speech. A reply in another language, one whose language is unclear, or one that service can't answer, goes to Google (below).
- **Google, for spoken replies**: The text of a reply played aloud (Listen or live talk) in Russian, Turkish, Amharic or an unclear language, or one Kokoro can't play, goes to Google's Gemini speech model, which turns it into speech.
- **Perplexity, to decide how a message is handled**: Each message you send, with up to four earlier messages of that chat, goes through OpenRouter to Perplexity's Decider model, which reads it to decide whether the answer needs a web search, which model answers it and how long that model thinks. It writes no reply.
- **Voice input and live talk**: When you use live voice input, your phone streams the audio to OpenAI directly, which writes it down as you speak; Raylem's server opens each call with a short-lived key that it keeps, so no key reaches your phone, and ends it when you stop. A recorded voice clip, which your phone sends to Raylem's server (each thing you say in live talk, or voice input that cannot stream live), is written down through OpenRouter: in English, Spanish, French, Portuguese, Russian and Turkish by a company that hosts OpenAI's Whisper speech model, in Amharic (and, in live talk, every other language) by Google's Gemini speech model, and otherwise, or when those fail, by OpenAI directly. What you say in live talk is then answered like a typed message (see AI model providers above).
- **Mathpix, for math photos**: Photos of math problems you scan, or send asking for a solution, go to Mathpix to read the math. Raylem asks Mathpix not to keep them to improve its service.
- **Tavily, for web search and photo lookups**: Search words Raylem writes from your message, which can include your city or, for nearby questions, your coordinates. If Tavily has no answer or does not respond, our server sends the same search words to DuckDuckGo instead. When your plan's daily web searches are used up, nothing is searched until the next day. You can turn web search and photo lookups off in Settings → Data controls.
- **PubChem, for chemistry**: The names or structures of chemicals in a chemistry question, to look up their properties. No account details are sent.
- **Expo, Apple and Google, for notifications**: A reminder's title and the text of each notification Raylem sends go through Expo's push service to Apple's (on iPhone) or Google's (on Android) push service, which delivers it to your phone.

Each of these services handles the data under its own terms and privacy policy. Avoid sharing anything you would not want them to process.

## Service Providers

- **OpenRouter** routes AI requests to the model providers above, and recorded voice clips in some languages to a speech-to-text host.
- **OpenAI** provides live voice input and writes down a voice clip the other speech models do not.
- **Mathpix** reads math in photos.
- **Tavily** provides web search and reference photos; DuckDuckGo is the backup.
- **PubChem** (U.S. National Center for Biotechnology Information) answers chemistry lookups.
- **Google** provides the voice for replies played aloud that Kokoro does not play, writes down voice clips in Amharic and in live talk's other languages, Google Sign-In, the small site icons shown beside web sources, and place names for your location on Android.
- **Apple** provides Sign in with Apple and place names for your location on iPhone.
- **RevenueCat**, with the App Store and Google Play, handles subscriptions and purchase status.
- **Sentry** receives crash and error reports.
- **Cloudflare R2** stores your files and photos.
- **Neon** hosts the database.
- **Upstash** hosts the cache, usage counters and background job queue.
- **Fly.io** hosts Raylem's servers.
- **Resend** delivers email.
- **Expo** delivers push notifications (through Apple's and Google's push services) and app updates.

Your phone talks to some of these directly: Google or Apple when you sign in, RevenueCat and the store when you buy, Expo for notifications and updates, OpenAI during live voice input, Sentry for crash reports, Google for site icons, and public code hosts when you run an HTML preview that loads their scripts.

## Data Storage

Your account data, conversations, memories, and limited product-event metadata are stored in a secure PostgreSQL database run by Neon; files are stored in Cloudflare R2. Connections to Raylem and between its services are encrypted. Sign-in tokens on your phone are kept in the device's secure storage, and the phone keeps a copy of recent chats so they open quickly; signing out clears that copy. Our providers may process data in the United States and other countries.

Crash and error reports hold technical details (device type, operating system, app version and where the error happened), and timing records for a sample of requests show which steps were slow. Raylem sends them without request bodies, search words, web addresses Raylem fetched or program variables, so message text and sign-in tokens stay out of them. An error on Raylem's server can carry your account id, so we can find it when you ask for help; crash reports from the phone carry none.

## How Long We Keep Data

- **Your account content** (profile, chats, shared links, memory, reminders and files) is kept until you delete it or delete your account.
- **Daily usage counts** are kept for 400 days (about 13 months), or until you delete your account.
- **Product events** are kept for 90 days, or until you delete your account. After that only daily totals remain, which are not linked to any account.
- **Unfinished uploads**, and temporary copies made while sending a file, are deleted automatically within about 1 to 24 hours.
- **Sign-in sessions** last up to 30 days without use; signing out, signing out everywhere or removing a device ends them at once.
- **Short-lived caches** (such as search results, memory and the home screen) expire on their own within an hour.
- **After you delete your account**, see [what is kept and for how long](/legal/delete-account).
- **Crash reports** are kept by Sentry for its retention period.
- **Database backups** keep a copy of the database for up to 35 days, so data you delete stays in them until they expire; they are encrypted and used only to recover from a failure, and if we ever restore one, every account deleted since that copy was made is deleted again.

## Your Rights

- **Export**: Download a portable JSON copy of your account data from Settings. The file includes an `export_limits` object describing operational limits.
- **Delete account**: Permanently delete your account and all associated data from Settings → Data controls → Delete your account. This is irreversible. You can also [request deletion without the app](/legal/delete-account).
- **Delete memories**: Remove individual learned facts from the Memory screen, or turn memory off.
- **Delete chats**: Delete one chat or clear all of them.
- **Shared links**: Anyone who has a chat's link can read its copy, without an account, until you delete it. Delete one link or all of them in Settings → Data controls → Shared links; deleting the chat or your account deletes its links too.
- **Turn things off**: Web search, location and notifications each have a switch in Settings.
- **AI processing**: Raylem cannot answer without the AI services above. You agree once: in the phone app by signing in; in the web app, or with an older account, on the screen that asks after sign-in. To stop it, delete your account (Settings → Data controls → Delete your account): nothing more goes to these services, and your data is deleted as described above.

Depending on where you live, you may also have the right to access, correct or delete your data, or to object to how it is used. Contact us to make a request.

## Children's Privacy

Raylem is not intended for users under 13. We do not knowingly collect data from children.

## Changes

We may update this policy. Material changes will be surfaced in the app. Check this page for the latest version; the effective date above shows when it last changed.

## Contact

If you have questions about this policy or your data, {contact}."""


def privacy_policy_markdown(support_email: str) -> str:
    return _PRIVACY_POLICY_MD.format(
        effective_date=LEGAL_EFFECTIVE_DATE,
        contact=contact_markdown(support_email),
    )
