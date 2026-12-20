---
name: major-cineplex-imax-seat-check
description: Use when Monsieur asks for a nearby Major Cineplex screening in Bangkok and a specific seat verified on the live booking map.
---

## Find a screening that is still bookable

1. Resolve « ce soir » in `Asia/Bangkok`. Use Monsieur’s known location to rank cinemas, but disclose if you are using his home as a fallback or his last GPS fix is stale. For IMAX, check Quartier CineArt (EmQuartier) and consider Paragon if the timing or seats are better.
2. Use listings such as `https://cinematic.asia/movie/<slug>` to discover showtimes, not to establish live seat availability. With `walter_browse(..., content_only=True)`, inspect `records[0].content` if the listing text is not at the top level. Confirm the date and read the time within its cinema and format block; the same time can occur at multiple cinemas.
3. Open the official Major Cineplex film page and inspect its showtime link. The booking route observed was `https://www.majorcineplex.com/booking2/search_showtime/movie=<id>`; discover the ID from the current film page rather than reusing an old one. Confirm the booking date, exact cinema, format, and time. Drop elapsed or disabled sessions even if an aggregator still lists them.

## Open and read the live seat map

1. Use a dedicated browser session: `B='/opt/walter-core/bin/walter-browser -s cine'; $B new; $B nav "$URL"`. In the Python tool use `await bash(command)`; `timeoutMs=` raised `TypeError`. Inspect the loaded page with `$B snap 'IMAX|ไอแมกซ์|ควอเทียร์|พารากอน'` or `$B eval 'document.body.innerText.slice(0,6000)'`. The booking UI can be in Thai even if discovery started on the English site.
2. Match both the exact time on an `<a>` and the cinema heading in its nearest relevant ancestor before clicking. For Quartier look for `ไอแมกซ์ เลเซอร์ ควอเทียร์`; for Paragon look for `ไอแมกซ์ เลเซอร์ พารากอน`. Inspect the matched block first; never click the first occurrence of a time globally. Capture the showtime block before opening the map. After clicking the time, wait for `#seatPlan`; if it does not appear, inspect `$B url` and a screenshot for a dialog or wrong match. Follow `human-in-the-loop-gate` if login, consent, or payment blocks progress.
3. Inspect rows and physical cell positions without clicking seats. With `$B eval`, use:
   ```js
   (() => {
     const rows = [...document.querySelectorAll('#seatPlan tr.tablerow')];
     const data = rows.flatMap(tr => {
       const row = tr.querySelector('.list-htd')?.innerText.trim();
       if (!row) return [];
       return [...tr.querySelectorAll('td')].map((td, col) => {
         const a = td.querySelector('a.seat-movie');
         return [row, col, a?.dataset.seat ?? '', a?.id ?? '',
                 a?.dataset.reserve ?? '', a?.dataset.seatType ?? '',
                 a?.dataset.price ?? ''];
       });
     });
     window.__s = JSON.stringify(data);
     return window.__s.length;
   })()
   ```
   Read the length from the eval JSON’s `result`, then read `window.__s.slice(start,end)` in small chunks (e.g. 4,000 characters), concatenate the decoded `result` strings in order, and JSON-decode once more. Or return just the relevant rows. Dumping the whole map in one call produced malformed JSON at about 20,000 characters.
4. On the observed map, `data-reserve='nrs'` marked available seats; cross-check that against the rendered legend and icons. Keep blank cells and aisle gaps when judging left/right position, and verify the screen and back of the room visually. Use `data-seat` for the actual seat label, not the cell index. For a pair, verify that both seats are free and physically adjacent on the same side of any aisle. Check the seat type and displayed price rather than assuming a Honeymoon seat is an ordinary single. Recommend a good fallback if the preferred area is taken.

## Deliver the evidence in the first reply

1. Recheck the chosen seat IDs just before capturing. To mark a recommendation without selecting or holding a seat, set `document.getElementById(id).style.outline = '5px solid #00e5ff'` for each verified ID, and scroll `document.querySelector('#seatPlan')` into view. Capture both the official showtime block and the marked seat plan with `$B shot /tmp/<name>.png`. Inspect both images with `read_image`; confirm the relevant showtime and seat labels are visible and the marks do not obscure the seat status.
2. Copy the PNGs into a descriptive task folder under `/user/Lucas/workspace/` and call `tools.present(files=[showtimes_path, plan_path])`. A screenshot saved to `/tmp` or inspected with `read_image` is not a delivered attachment. Include the presented links and the official Major booking URL in the first reply. If the map requires clicking the time from that URL, say so rather than implying there is a direct map link.
3. Give the venue, format, local showtime, seat label, and why that position works. State when availability was checked and that the seat is not held; finding a place is not authorization to book or pay.
