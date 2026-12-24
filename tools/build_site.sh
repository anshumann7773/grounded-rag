#!/bin/sh
# Put the public demo together: the web page, recorded answers, and the search for the browser.
#   sh tools/build_site.sh OUTPUT_FOLDER     (after `python -m grounded sync` and tools/record_demo.py)
set -e
out="$1"
docs="$(ls -d data/handbook/* | tail -1)"
mkdir -p "$out"
cp -R web/. "$out"
sed 's/<html /<html data-recorded /' web/index.html > "$out/index.html"
python -m tools.build_live "$docs" "$out/live/data"
npm pack onnxruntime-web@1.31.1 --silent --pack-destination "$out"
mkdir -p "$out/live/ort"
tar -xzf "$out"/onnxruntime-web-*.tgz -C "$out/live/ort" --strip-components 2 \
  package/dist/ort.wasm.min.mjs package/dist/ort-wasm-simd-threaded.mjs package/dist/ort-wasm-simd-threaded.wasm
rm "$out"/onnxruntime-web-*.tgz
touch "$out/.nojekyll"
du -sh "$out"
