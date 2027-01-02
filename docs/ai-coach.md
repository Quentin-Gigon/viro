# Your own AI as a coach

Viro has no AI of its own. If you have an account with ChatGPT or Claude, you can connect it, say what you want to ride, and get a workout in your own watts. You never need this to ride.

## Connect it

Press **Connect ChatGPT or Claude** under **Add your AI coach** on the home screen. The button is also on **Workouts** and in **Ride settings**.

| | With your subscription | With an API key |
| --- | --- | --- |
| **ChatGPT** | Yes: **Continue with ChatGPT** opens OpenAI’s sign-in in your browser. Asking uses your plan. | Yes, from [platform.openai.com/api-keys](https://platform.openai.com/api-keys). OpenAI bills it apart from your plan. |
| **Claude** | No. Anthropic [does not let other apps](https://code.claude.com/docs/en/legal-and-compliance) offer a Claude sign-in or use a Free, Pro or Max plan. | Yes, from the [Claude Console](https://platform.claude.com/settings/keys). Anthropic bills it apart from your plan. |

**Continue with ChatGPT** works in the Mac app, and in the browser on the computer that runs Viro. On an iPhone or iPad, or when you open your Viro server from another device, use an API key, or sign in once on the computer that runs Viro. OpenAI decides which plans may be used this way.

Set a spending limit at your provider if you use an API key.

## Ask

Say how long you have, how you feel and what you want. Viro shows the steps, the watts and a short reason. Then press **Use this workout**, or ask for a change. The workout is also kept under **Workouts**, where you can edit a copy.

An AI can be wrong, and it is no doctor. Look at the targets before you ride, and stop if anything hurts. Viro refuses an answer with impossible targets, but it cannot tell if a workout is wise. The workout never starts by itself.

## What is sent, and where the key is

Only when you ask, Viro sends to your provider: what you typed, today’s date, your FTP and weight, today’s advice from a [coach](coach.md) if you have one, the workout it suggested just before, and your last 12 rides (date, title, length, power, heart rate, effort and your notes). It does not send your name, your position, your routes or the second-by-second recording. Your provider’s own privacy rules apply to what it receives.

The key or sign-in is in a file only your user account can read: `ai.json` beside the ride log on a Viro server, or in the app’s own folder. It is not encrypted. The page in the browser never gets it. **Disconnect** deletes it and, for a ChatGPT sign-in, tells OpenAI to end it. A random number for this computer and the registration OpenAI gave it stay, because OpenAI asks for the same ones next time. An API key you no longer need should also be deleted at the provider.

## How it works

`bridge/ai.py` does this for a Viro server and `ios/Ride/OwnAI.swift` in the app. They follow each other, and `tests/test_ai.py` and `ios/Tests/AIChecks.swift` test the same cases. Change both.

| Request | Does |
| --- | --- |
| `GET /api/ai` | Which AI is connected, never the key. |
| `POST /api/ai/key` | Checks a key with the provider’s list of models, then keeps it. |
| `POST /api/ai/signin`, `/stop` | Opens the browser for [Sign in with ChatGPT](https://developers.openai.com/siwc/token-sharing-open-source/sign-in) and waits up to five minutes on `127.0.0.1` for it to come back. |
| `POST /api/ai/forget` | Disconnects. |
| `POST /api/ai/ask` | Sends one question and returns the text. |

`studio/ai.mjs` writes the question and the JSON schema of the answer. The AI answers in percent of FTP. Viro checks every number and turns it into watts.

Viro uses `claude-opus-5-5`, the first model OpenAI lists for your ChatGPT plan, or `gpt-6.1-sol` with an OpenAI key. They are set at the top of both files.

The tests use a pretend provider. `tests/ai_smoke.py` goes through the screens in a real browser, like the other [browser tests](development.md).
