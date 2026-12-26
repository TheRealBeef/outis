# Outis

<p align="center">
  <img src="assets/branding/outis-logo.png" alt="Outis" width="96">
  <br><b>Nobody can help you with that</b>
</p>

Self-hosted AI chat, agents, projects, and more. Works with local models and cloud APIs. Outis is a fork of [Odysseus](https://github.com/odysseus-dev/odysseus), and the name is Greek for "nobody".

<p align="center">
  <img src="assets/demo/outis.webp" alt="Outis: approving a plan, the wiki and the project board">
  <br><sub>Demo data and scripted replies</sub>
</p>

## Features

- Chat with agents that can use your files, the web, your email and bash in a sandbox
- The agent can write a plan first, and you edit and approve it before it starts
- Projects with boards, timelines, files and chats
- A wiki made of Markdown files, which you can also open in Obsidian
- Email, tasks and calendar
- A document editor that exports to PDF, Word and LaTeX
- Web research that lists its sources
- Automations that run on a schedule or when something happens
- Charts, animations, images and video
- An Android app

## What you need

- A PC or server with 4 GB of RAM and 10 GB of free disk space
- Docker:
  - **Windows and Mac:** install [Docker Desktop](https://docs.docker.com/get-started/get-docker/), open it and wait until it says it's running.
  - **Linux:** run these commands, then log out and back in:
    ```bash
    curl -fsSL https://get.docker.com | sudo sh
    sudo usermod -aG docker $USER
    ```
- [Git](https://git-scm.com/downloads)
- An AI model. This can be a program that runs models on your own PC, such as [Ollama](https://ollama.com), [LM Studio](https://lmstudio.ai), llama.cpp or [NInfer](https://github.com/Neroued/ninfer), or an API key from a service such as OpenAI or Anthropic. The agents only work with models that support tool calling. The page of the model usually says "tools" or "tool use" if it does.

The commands below go in a terminal. On Windows, use PowerShell and leave out the word `sudo`.

## Installation

### Step 1: Start Outis

Run these commands:

```bash
git clone https://github.com/TheRealBeef/outis.git
cd outis
docker compose up -d
```

The first start downloads a few GB, so give it some time.

### Step 2: Sign in

Outis creates a password the first time it starts. Run this to see it:

```bash
docker compose logs outis
```

Look for the line that says `Temporary password`. If it's not there yet, wait a minute and try again.

Open http://localhost:7011 in your browser and sign in with the name `admin` and that password.

**Is Outis on a different PC than your browser?** Run this on the PC with the browser, with your own user name and the address of the server. Keep the window open, and the link above will work:

```bash
ssh -L 7011:localhost:7011 user@192.168.1.20
```

To get a permanent address, see [Use Outis on your phone and other devices](#use-outis-on-your-phone-and-other-devices).

### Step 3: Add your model

The Set up page opens after you sign in. If you closed it, you can find it under **Settings > Set up**.

**With an API key:** click **Add host...**, pick **Cloud API**, choose your service and paste the key. Then follow the rest of the steps.

**With your own model program:** first make sure Outis can connect to it.

- **LM Studio:** open the Developer tab, load your model, turn on "Serve on Local Network" in the server settings and start the server.
- **Ollama on Windows or Mac:** turn on "Expose Ollama to the network" in its settings.
- **Ollama on Linux:** run `sudo systemctl edit ollama`, add these two lines, save, and run `sudo systemctl restart ollama`:
  ```ini
  [Service]
  Environment="OLLAMA_HOST=0.0.0.0"
  ```
- **NInfer:** set `server.host = "0.0.0.0"` in its config file and restart it. If you also set an `api_key` there, enter it as the token in Outis.
- **llama.cpp:** start `llama-server` with `--host 0.0.0.0`.

Then click **Add host...** in Outis, pick **Model server** and enter the address:

| Program | On the same PC as Outis | On another PC (example) |
|---|---|---|
| Ollama | `http://host.docker.internal:11434/v1` | `http://192.168.1.50:11434/v1` |
| LM Studio | `http://host.docker.internal:1234/v1` | `http://192.168.1.50:1234/v1` |
| NInfer or llama.cpp | `http://host.docker.internal:8080/v1` | `http://192.168.1.50:8080/v1` |

For another PC, replace `192.168.1.50` with the address of that PC. Then follow the rest of the steps.

That's it, you can start chatting. Everything below is optional.

## Add-ons

You turn on add-ons in a settings file called `.env`. Go to the `outis` folder and create it:

```bash
cp .env.example .env
```

Then open it:

- **Windows:** `notepad .env`
- **Mac:** `open -e .env`
- **Linux:** `nano .env`

Lines that start with a `#` are turned off. To use a setting, remove the `#` and fill in your value.

All add-ons go in the same `COMPOSE_FILE` line, separated by a `:`. Only have one of these lines in the file. With all the add-ons below it looks like this:

```bash
COMPOSE_FILE=docker-compose.yml:docker/sandbox.yml:docker/webexplorer.yml:docker/wake-on-lan.yml
```

Leave out the ones you don't want.

### Let the agent run bash commands in a sandbox

This add-on gives the agent a sandbox, which is a separate container where it can run bash commands, use Python, make PDFs with LaTeX and render video. It can't touch the rest of your PC. You need another 4 GB of RAM and 10 GB of disk space. It's only tested on Linux.

1. Add `docker/sandbox.yml` to the `COMPOSE_FILE` line:
   ```bash
   COMPOSE_FILE=docker-compose.yml:docker/sandbox.yml
   ```
2. Run this. The first time takes a while because it has to build the container.
   ```bash
   docker compose up -d
   ```
3. To check that it works, ask the agent in a chat to run `python --version`.
4. On Linux, [add the firewall](#add-the-firewall).

Files you want to share with the agent go in the `workspace` folder. If you can't edit the files the agent made on Linux, run these two commands, then log out and back in:

```bash
sudo groupadd -g 1500 outis-ws
sudo usermod -aG outis-ws $USER
```

The agent can only download from the sites listed in `docker/egress-proxy/allowlist`. To use your own list, copy that file to `allowlist.txt`, add your sites the same way, set `EGRESS_ALLOWLIST=./allowlist.txt` in `.env` and run `docker compose up -d`. If you change the list later, run `docker compose restart egress-proxy`.

### Read more web pages

Some web pages only work with JavaScript, and Outis can't read those on its own. This add-on opens them in a real browser. You need another 3 GB of RAM.

1. Add `docker/webexplorer.yml` to the `COMPOSE_FILE` line:
   ```bash
   COMPOSE_FILE=docker-compose.yml:docker/webexplorer.yml
   ```
2. Set `WEBEXPLORER_TOKEN` to a long random password that you make up. Only use letters and numbers. You don't have to remember it.
   ```bash
   WEBEXPLORER_TOKEN=your-random-password
   ```
3. Run:
   ```bash
   docker compose up -d
   ```
4. To check that it works, ask the agent in a chat to read a web page.
5. On Linux, [add the firewall](#add-the-firewall).

### Add the firewall

This is for Linux, if you use one of the two add-ons above. It stops them from connecting to other devices on your network.

```bash
sudo install docker/*-firewall.sh /usr/local/sbin/
sudo cp docker/outis-firewall.service /etc/systemd/system/
sudo systemctl enable --now outis-firewall
```

To check that it works, run `systemctl status outis-firewall`. It should say `active (exited)`.

### Wake up a second PC

If your models run on a second PC, this add-on can wake it up automatically when you send a message, so it can sleep the rest of the time. Outis has to run on Linux for this. Follow the [wake-on-LAN guide](docker/wake-proxy/README.md).

### Use your graphics card

You only need this for speech and image tools that run inside Outis. Your model program already uses the graphics card by itself.

- **NVIDIA:** add `docker/gpu.nvidia.yml` to the `COMPOSE_FILE` line. On Linux, run `scripts/ops/check-docker-gpu.sh` to check that it works.
- **AMD:** add `docker/gpu.amd.yml`, and check it with `scripts/ops/check-docker-amd-gpu.sh`.

### Other settings

The `.env` file has the most common settings. All the others are in [ENVIRONMENT.md](docker/ENVIRONMENT.md). If you want to run Outis with Portainer or without Docker, see [DEV.md](DEV.md).

## Use Outis on your phone and other devices

Outis only works on the PC it's installed on until you set this up. The easiest way is [Tailscale](https://tailscale.com/download), which is free and connects your devices privately.

1. Install Tailscale on the PC with Outis and on your phone, and sign in to the same account on both.
2. On the PC with Outis, run the command for your system:
   - **Linux:** `sudo tailscale serve --bg 7011`
   - **Windows:** `tailscale serve --bg 7011`
   - **Mac:** `/Applications/Tailscale.app/Contents/MacOS/Tailscale serve --bg 7011`

   It may ask you to open a link first to turn on HTTPS. After that it shows an address that starts with `https://`. This is your Outis address.
3. In Outis, go to **Settings > Users & server** and enter the address under **Public URL**.
4. Open the address on your phone and sign in.
   - **iPhone:** in Safari, tap Share, then Add to Home Screen.
   - **Android:** install the app from the [releases page](https://github.com/TheRealBeef/outis/releases), or add the page to your home screen.

The PC with Outis has to be on, and Tailscale has to be running on both devices.

If you already use another reverse proxy, point it at `127.0.0.1:7011`.

## Backup

Everything you make in Outis is in the `data` folder. Run these commands in the `outis` folder. They stop Outis, save the folder to one file and start Outis again:

```bash
docker compose stop outis
sudo tar czf outis-backup.tar.gz data
docker compose start outis
```

Copy `outis-backup.tar.gz` to another PC or drive, and keep it private, because it also has your passwords and keys in it. If you have a `.env` file or a `workspace` folder, copy those too.

To restore a backup:

```bash
docker compose stop outis
sudo mv data data-old
sudo tar xzf outis-backup.tar.gz
docker compose start outis
```

Sign in and check that your chats are there. After that you can delete `data-old`.

## Updating

1. Make a [backup](#backup).
2. Run these commands in the `outis` folder:
   ```bash
   git pull
   docker compose pull outis
   docker compose up -d
   ```
3. If you use add-ons, update those too:
   - **Sandbox:** `docker compose build sandbox egress-proxy`
   - **Web pages:** `docker compose build webexplorer`

   Then run `docker compose up -d` again.

## Using Outis

Type a message to start. These also work in the message box:

- `/` shows the commands
- `#` adds a wiki page, task or document to your message
- `+` adds a file from the workspace
- `@` adds a person, company or thing Outis knows about

Press `Ctrl+K` to search. There's a full [manual](resources/manual/Manual.md), which you can also read in the app under Wiki.

## If something doesn't work

- **"Port is already allocated" or "address already in use":** another program uses the same port. [Create the `.env` file](#add-ons) and look at the number in the message:
  - 7011: set `APP_PORT=7012`, and use 7012 in the address of Outis too
  - 8180: set `SEARXNG_HOST_PORT=8181`
  - 8100: set `CHROMADB_HOST_PORT=8101`

  Then run `docker compose up -d` again.
- **"Cannot connect to the Docker daemon":** Docker isn't running. On Windows and Mac, open Docker Desktop.
- **"Permission denied" from Docker on Linux:** log out and back in after installing Docker.
- **Outis can't reach your model:** check that it accepts connections, see [step 3](#step-3-add-your-model). A firewall on that PC can also block it.
- **You have an Odysseus data folder:** Outis can't open it. Start with an empty `data` folder.
- **Something else:** run `docker compose logs outis` and look at the last lines. If that doesn't help, [open an issue](https://github.com/TheRealBeef/outis/issues).

## Contributing

Issues and pull requests are welcome. See [DEV.md](DEV.md) for building and tests, and [SECURITY.md](SECURITY.md) for reporting security problems.

## Credits

Based on [Odysseus](https://github.com/odysseus-dev/odysseus) by Felix Kjellberg and contributors. Everything else is in [ACKNOWLEDGMENTS](licenses/ACKNOWLEDGMENTS.md).

## Changelog

See [CHANGELOG.md](CHANGELOG.md).

## License

[AGPL-3.0-or-later](LICENSE)
