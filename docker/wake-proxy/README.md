# Wake up a second PC

If your models run on a second PC, this add-on wakes it up when you send a message. Outis then waits until the model is ready. Outis has to run on Linux for this, and both PCs have to be on the same network.

## On the PC with the models

1. Connect it to your router with a cable. Most PCs don't wake up over Wi-Fi.
2. Turn on Wake-on-LAN in the BIOS.
3. Turn it on in the system too:
   - **Windows:** Device Manager > your network card > Properties > Power Management, and allow a magic packet to wake the PC.
   - **Linux:** run `nmcli connection show` and find the name of your cable connection. Then run this with that name, and restart the PC:
     ```bash
     nmcli connection modify "Wired connection 1" 802-3-ethernet.wake-on-lan magic
     ```
4. Write down the MAC address of the network card. It looks like `aa:bb:cc:dd:ee:f0`. On Linux it's shown by `ip link`, on Windows by `ipconfig /all`.
5. Give the PC a fixed address in the settings of your router, for example `192.168.1.50`.
6. Make sure the model program starts by itself and accepts connections from the network, see step 3 of the [README](../../README.md#step-3-add-your-model).
7. Let the PC go to sleep after a while in its power settings. Don't make it too short, because some systems only look at the mouse and keyboard and can go to sleep during a long answer.

## On the PC with Outis

1. Open the `.env` file and add `docker/wake-on-lan.yml` to the end of the `COMPOSE_FILE` line. If you have other add-ons, keep them in the line:
   ```bash
   COMPOSE_FILE=docker-compose.yml:docker/wake-on-lan.yml
   ```
2. Add these lines, with the address and MAC address of the other PC:
   ```bash
   WAKE_TARGET_HOST=192.168.1.50
   WAKE_WOL_MAC=aa:bb:cc:dd:ee:f0
   WAKE_ROUTES=11434:11434
   ```
   `11434` is the port of Ollama. For LM Studio, use `1234:1234`, and for NInfer or llama.cpp `8080:8080`.
3. Run:
   ```bash
   docker compose up -d
   ```
4. In Outis, go to **Settings > Hosts** and use `http://host.docker.internal:11434/v1` as the address. If you already added this PC, change the address in its settings.

These settings are optional:

| Variable | Default | |
|---|---|---|
| `WAKE_ROUTES` | required | Port on the PC with Outis, then port on the other PC. Separate several with commas |
| `WAKE_WOL_BROADCAST` | `255.255.255.255` | If the PC doesn't wake up, try the broadcast address of your network, for example `192.168.1.255` |
| `WAKE_TIMEOUT_S` | `300` | How many seconds Outis waits for the PC |
| `WAKE_LISTEN_HOST` | `172.17.0.1` | The address the add-on listens on. By default only containers can reach it |

If you use the `ufw` firewall on the PC with Outis, allow the port:

```bash
sudo ufw allow from 172.16.0.0/12 to any port 11434 proto tcp
```

## Check

1. Put the PC with the models to sleep.
2. Run this on the PC with Outis:
   ```bash
   docker compose exec outis curl -sS -m 300 http://host.docker.internal:11434/v1/models
   ```
3. `docker compose logs wake-proxy` shows if it was woken up and how long it took.

| Problem | Likely cause |
|---|---|
| Times out | Wake-on-LAN is off in the BIOS or system, wrong MAC, or no power |
| Wakes only with a cable reconnect | The network card is powered down: look for "ErP" or "Deep sleep" in the BIOS |
| Never sleeps | Something keeps connecting: a tab showing models, or warm-up / keep-alive on the host in Outis |
