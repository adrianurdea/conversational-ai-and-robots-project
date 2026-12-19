# Gold days of the live evaluation (9 December)

The 3 gold days the course gave us after the live evaluation, and the robot's descriptions of the 6 photos.

| file | persona | use |
|---|---|---|
| `day9_kofi_busdriver.json` | Kofi, bus driver, The Hague | **development**: we may test every change on it |
| `day13_jan_birdwatcher.json` | Jan, retired birdwatcher, Alkmaar | **held out**: only once, at the end, for the report |
| `day6_marieke_translator.json` | Marike, translator, Nijmegen | **held out**: only once, at the end, for the report |
| `photos.json` | the photo descriptions our agent got in the live test (per persona) | for the simulated test |

Do **not** copy these files into `ma-communicative-robots/data/example_days/`: our agent reads that folder for its
examples (`get_example_words`), so it would see the answers.

The photos themselves and the recordings of the 6 chats are not included. The recordings have the professors' voices.

Score a chat: `notebooks/day_evaluation.ipynb` (one chat) or `notebooks/report.ipynb` (all six, section 1).
