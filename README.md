# auralora-pinterest-automation

Publishes 6 Pins a day to the AURALORA Pinterest account (`auraloraliving`) through Buffer's free plan.

- `queue.json`: the Pins, in publishing order (title, description, board, link, image, alt text)
- `state.json`: Pins already handed to Buffer, written by the workflow
- `images/`: images that are not hosted on Shopify
- `post.py`: keeps Buffer filled about one day ahead, at 9am, 12pm, 3pm, 5pm, 7pm and 9pm New York time (winter)

## Setup
1. In Buffer, create an API key.
2. Here, open Settings > Secrets and variables > Actions > New repository secret. Name: `BUFFER_API_KEY`.

## Test
Actions > Daily Pins > Run workflow. Keep "Only show what would be scheduled" on to publish nothing.

A Pin is skipped when its image or product page is offline. To stop everything, disable the workflow in the Actions tab.

## Status (2026-12-15)

Paused. All 60 Pins in `queue.json` were scheduled directly in Pinterest (22 December 2026 to 1 January 2027),
and `state.json` marks them as done so this automation never publishes them a second time.
