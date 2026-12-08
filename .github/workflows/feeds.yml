name: Build FindPrice feeds

on:
  schedule:
    - cron: "17 2,14 * * *"   # twice a day: 04:17 and 16:17 SAST
  workflow_dispatch:           # "Run workflow" button for a manual refresh

permissions:
  contents: read
  pages: write
  id-token: write

concurrency:
  group: pages
  cancel-in-progress: true

jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"

      # ---- One line per store. Add new stores here. ----
      - name: Zalemart
        run: python findprice_feed.py --store https://www.zalemart.co.za --name zalemart --out-dir public --link-params "sca_ref=12844602.5mlhHRpUby&utm_source=findprice&utm_medium=comparison"

      # - name: Sustainable
      #   run: python findprice_feed.py --store https://www.sustainable.co.za --name sustainable --out-dir public --link-params "utm_source=findprice&utm_medium=comparison"
      # ---------------------------------------------------

      - name: Index page
        run: |
          {
            echo "<h1>FindPrice feeds</h1><ul>"
            for f in public/*.xml public/*.csv; do n=$(basename "$f"); echo "<li><a href=\"$n\">$n</a></li>"; done
            echo "</ul><p>Updated $(date -u)</p>"
          } > public/index.html

      - uses: actions/upload-pages-artifact@v3
        with:
          path: public

  deploy:
    needs: build
    runs-on: ubuntu-latest
    environment:
      name: github-pages
      url: ${{ steps.deployment.outputs.page_url }}
    steps:
      - id: deployment
        uses: actions/deploy-pages@v4
