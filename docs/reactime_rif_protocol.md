# ReacTime Championship ↔ FinishLynx по «RIF Port» (записано 15.12.2026, ReacTime 2.04)

Источник: tools/lynx_spy.ps1 между ReacTime (FinishLynx RIF Port = Network connect 127.0.0.1:1998) и FinishLynx
(ReacTime Port = Network listen 1999). Демо-забег 29-3-1.

- TCP. ReacTime — клиент, подключается и держит соединение. FinishLynx — сервер.
- Обмен по запросу FinishLynx (кнопка Import ReacTime Data), ReacTime сам ничего не шлёт.
- FinishLynx → ReacTime одним пакетом 41 байт (из zip, точно):
  `f1 01 00 1e 02 81 01 01 6b 72 69 4b 01 00 00 00 03 00 02 00 01 00 00 00 01 00 00 00 d1 5f`
  (служебная шапка Lynx, внутри «kriK») + `01 52 52 51 02 30 2c 30 2c 30 04` = `SOH RRQ STX 0,0,0 EOT`.
  Проверено 15.12 (4 запроса подряд в одном соединении): шапка не меняется — Сборщик шлёт эти 41 байт как есть.
  Соединение одно, держится между запросами; ответ приходит за ~10 мс.
   (0,0,0 = текущий забег; в ReacTime включено «Ignore event,round,heat numbers»).
- ReacTime → FinishLynx (однобайтовый текст, хотя RIF Code Set = Unicode — проверить):
  `SOH RRP STX` `29,3,1,100 Meter Hurdles Women\r\n`
  `,230,1,Merriman,Donica,Ohio State,0.423\r\n` (номер, дорожка, фамилия, имя, принадлежность, реакция) … `EOT`
- Фальстарт/DNS в записи не было — как выглядят, проверить на настоящем старте.

План для Сборщика (режим reaction на компьютере FinishLynx):
- слушать 1998 вместо FinishLynx; после подключения ReacTime раз в 1 с слать RRQ 0,0,0;
- RRP изменился → реакция по дорожкам на табло (<0,100 — фальстарт) и на портал;
- по желанию — отдавать то же FinishLynx: Сборщик сам подключается к FinishLynx 1999 как ReacTime и отвечает на его RRQ.
