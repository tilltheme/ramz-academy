#!/bin/sh
# The Part 2 flip book (site/…/part-2/book.html) shows the PDF's own pages as pictures: one JPEG a page, 120 dpi.
# Run after the PDF is built (npm run pdf:2 does it). Usage: sh book_pages.sh <part2.pdf> <out-dir>
set -e
pdf="$1"; out="$2"
rm -rf "$out"; mkdir -p "$out"
pdftoppm -r 120 -jpeg -jpegopt quality=74,progressive=y "$pdf" "$out/p"
# pdftoppm names them p-01.jpg … p-24.jpg; keep the plain p01.jpg the book asks for
for f in "$out"/p-*.jpg; do b=$(basename "$f" .jpg); mv "$f" "$out/p${b#p-}.jpg"; done
ls "$out" | wc -l
