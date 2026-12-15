# ReacTime Championship ↔ FinishLynx по «RIF Port» (записано 15.12.2026, ReacTime 2.04)

Источник: tools/lynx_spy.ps1 между ReacTime (FinishLynx RIF Port = Network connect 127.0.0.1:1998) и FinishLynx
(ReacTime Port = Network listen 1999). Демо-забег 29-3-1.

- TCP. ReacTime — клиент, подключается и держит соединение. FinishLynx — сервер.
- Обмен по запросу FinishLynx (кнопка Import ReacTime Data), ReacTime сам ничего не шлёт.
- FinishLynx → ReacTime: [служебные байты, 41 байт — в загруженном логе испорчены, нужен лог в zip] затем
  `SOH RRQ STX 0,0,0 EOT` (0,0,0 = текущий забег; в ReacTime включено «Ignore event,round,heat numbers»).
- ReacTime → FinishLynx (однобайтовый текст, хотя RIF Code Set = Unicode — проверить):
  `SOH RRP STX` `29,3,1,100 Meter Hurdles Women\r\n`
  `,230,1,Merriman,Donica,Ohio State,0.423\r\n` (номер, дорожка, фамилия, имя, принадлежность, реакция) … `EOT`
- Фальстарт/DNS в записи не было — как выглядят, проверить на настоящем старте.

План для Сборщика (режим reaction на компьютере FinishLynx):
- слушать 1998 вместо FinishLynx; после подключения ReacTime раз в 1 с слать RRQ 0,0,0;
- RRP изменился → реакция по дорожкам на табло (<0,100 — фальстарт) и на портал;
- по желанию — отдавать то же FinishLynx: Сборщик сам подключается к FinishLynx 1999 как ReacTime и отвечает на его RRQ.
