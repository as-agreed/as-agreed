# Send the map, not the data

Do you run a pipeline of agents? You can see where its claims lose their status, and show no one your text. Draw the map on your own machine and send only the picture. We would be glad to see it.

**Not validated.** The map reads each claim's status from its wording, by a word list. No second reader has checked that list. So its counts show where to look. They are not a measurement.

## How

1. Put one file per step of your pipeline in a folder, named in order: `01-order.md`, `02-research.md`, `03-summary.md`, and so on.
2. In the first file, mark with `[!]` each sentence that must reach the end, just before its full stop.
3. From this repository, run:

   ```
   python3 ledger.py run path/to/your-folder --against-all --only hedged,not_found,sourced,dated,must --fail-on danger,dropped_must
   ```

4. Open `flow.svg` in that folder. It holds no claim text. It does hold your folder's name as its title, your file names as stage names, and the time of drawing. The stage names and the picture's tooltips come from the file names, so rename the files. Rename the folder, or add `--title "my pipeline"` to the command. Look at the picture before you send it.
5. Open an issue here with the "Send a map" template and attach the SVG. Tell us the shape of the pipeline: one lead agent with helpers, a line of stages, or a mesh. Name the engine, if there is one. An issue is public, so post only a map you are happy to show. To send one privately, write to hello@bizbuilderai.com.

## What happens to it

Each map is read for one thing. In pipelines shaped like yours, where did claims keep or lose their status? Did the sentences marked `[!]` arrive? Maps are compared only as counts, by pipeline shape. Ask, and a map you sent is taken out.

## Why the picture is enough

The question is where the status of a claim falls off. It is not what your pipeline says. The map answers it with counts per step, so your data stays where it is.
