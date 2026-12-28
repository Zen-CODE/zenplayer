# ZenPlayerLit

ZenPlayerLit is a Streamlit UI for the ZenPlayer kivy audio player. It uses Streamlit
for the UI and plugins into ZenPlayer via the Swagger / OpenAPI V3 spec interface.

## Layout

The Layout of the UI is planned as follows:

*  Image
* PCName and IP
* CPU Percentage
* Memory Percentage
* Network traffic
* Buttons for:
  * Sleep
  * Shutdown
  * Reboot

## One line launch with env file.
```bash
set -a && source ../.env.local && set +a && streamlit run main.py --server.headless true
```
