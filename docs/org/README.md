# Analysis computing org chart

`org.yaml` is the only file to edit. Everything else here is built from it:

| file | what it is |
|---|---|
| `org.yaml` | names, groups, subgroups and reporting lines |
| `build_org.py` | writes `org.html` and `org.md` from `org.yaml` |
| `render.sh` | runs `build_org.py`, then renders `org.html` to `org.png` |
| `org.png` | the chart as a 16:9 slide, 3840x2160 |
| `org.md` | the same data as a table, for docs, email and forms |

To change a name, edit `org.yaml` and run:

```bash
docs/org/render.sh
```

`render.sh` uses the Chrome and puppeteer that mermaid-cli installs
(`npm install -g @mermaid-js/mermaid-cli`, then
`npx @puppeteer/browsers install chrome@131.0.6778.204`). Override their
locations with `CHROME=` and `PUPPETEER=`. It fails rather than cropping
when the chart grows taller than the slide.

Each group is one column, left to right in the order of `org.yaml`.
Groups that report to the Operations Coordinators must come last, so
that no connecting line crosses another; `build_org.py` refuses any
other order.
