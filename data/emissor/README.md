# The 6 live chats as EMISSOR scenarios

For the course's conversation analyses (`notebooks/conversation/`), with their scores in `<scenario>/evaluation/`.
Made with `scripts/get_emissor_data.py` from the recordings of the live test, which are not included because they
have the professors' voices. Only the text is here. In the context of each scenario, the location
only keeps the city and the country.

| scenario | chat in `conversations/` | persona | channel |
|---|---|---|---|
| `9ef05cde-34f0-4882-8349-94ac42dd00f4` | `2026-12-09_1505_yan_group1_v0.5.5` | Jan (heard as "Yan") | spoken, professor on Leolani |
| `84b5790b-b778-4324-8705-bfd66eb8c8d5` | `2026-12-09_1516_marike_group1_v0.5.5` | Marike | spoken, professor on Leolani |
| `f1ccc431-1deb-487a-b59d-a88a0d2a6df8` | `2026-12-09_1529_kofi_group1_v0.5.5` | Kofi | spoken, professor on Leolani |
| `aca23a12-6275-4191-b706-909f960958b7` | `2026-12-09_1539_jan_group1_v0.5.5` | Jan | typed, course's simulated user |
| `fc91e763-ff06-466c-be9e-a8bc67940ab5` | `2026-12-09_1550_marike_group1_v0.5.5` | Marike | typed, course's simulated user |
| `6cbbc691-f52f-4f15-aff5-63ddd6bc4ed1` | `2026-12-09_1600_kofi_group1_v0.5.5` | Kofi | typed, course's simulated user |

**The spoken chats are not as they were recorded.** The recordings of the spoken chats have no text for the user:
only voice activity in `audio.json`, and 1 or 2 user turns ("yes") in `text.json`. So the robot's turns come from
the recording, and the user turns from our turn log (`turns.jsonl`: what our agent got from the speech
recognition, with the pieces of a sentence joined). Those turns have the annotation source `group1_turn_log`, and
their times only keep the order (1 ms apart). 15 (Jan), 9 (Marike) and 13 (Kofi) questions of our log are not in the recording (the
service did not send them because the user spoke again); they stay out. The typed chats are copied as they
were recorded.
