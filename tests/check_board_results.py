"""Verify board results and clean refreshes in Edge."""

from playwright.sync_api import expect, sync_playwright

from check_approved_board_capture import serve


def analyze(page, cards):
    page.locator("#cards").fill("\n".join(cards))
    button = page.locator("#analyze")
    button.click()
    expect(button).to_be_enabled(timeout=25000)
    expect(page.locator("#results .threat-hero")).to_be_visible(timeout=25000)


def check_results(page):
    results = page.locator("#combo-details")
    analyze(page, ["Mikaeus, the Unhallowed", "Triskelion"])
    expect(page.locator("#results .level-chip")).to_have_text("Potential finishing combo")
    expect(page.locator("#table-results .level-chip")).to_have_text("Potential finishing combo")
    combo = results.locator(".combo").filter(has=page.locator('a[href$="/628-1495/"]'))
    combo.get_by_text("How this combo works").click()
    expect(combo.get_by_role("list", name="Prerequisites")).to_contain_text(
        "Triskelion has at least two +1/+1 counters on it."
    )
    expect(combo.get_by_role("list", name="Steps").locator("li").first).to_be_visible()
    assert page.evaluate("""() => {
      const result = name => iTyrantUI.finishingCombo({results: [{name}]});
      return result('Infinite lifeloss') && !result('Near-infinite damage') && !result('Infinite damage to creatures');
    }""")

    analyze(page, ["Sol Ring", "Clock of Omens"])
    expect(results).to_contain_text("Clock of Omens can untap Sol Ring by tapping two untapped artifacts you control.")
    results.get_by_text("Card mechanics", exact=True).click()
    mana_rock = results.get_by_role("link", name="Mana rock", exact=True)
    expect(mana_rock).to_have_attribute("href", "https://scryfall.com/search?q=otag%3Amana-rock")
    results.get_by_role("button", name="Sol Ring. Show card", exact=True).first.click()
    viewer = page.locator("#card-viewer")
    expect(viewer.get_by_role("link", name="Mana rock", exact=True)).to_be_visible()
    viewer.get_by_role("button", name="Close card").click()
    expect(viewer).to_be_hidden()

    analyze(page, ["Spellweaver Helix", "Dragon's Approach", "Coveted Prize"])
    copy = results.locator(".combo").filter(has=page.locator('a[href$="/1054-1538-1735/"]'))
    expect(copy.get_by_role("button", name="Dragon's Approach, 1 of 2 present, needs 1 copy. Show card")).to_be_visible()
    expect(copy.get_by_text("Needs 1 more", exact=True)).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth === innerWidth")


def check_refresh_and_stale_table(browser, url):
    context = browser.new_context()
    context.route("https://**", lambda route: route.abort())
    try:
        page = context.new_page()
        page.goto(url + "?dev=1")
        page.evaluate("""() => {
          localStorage.setItem('ityrant.board.v1.1', JSON.stringify({fields: {cards: 'Swamp'}}));
          localStorage.setItem('ityrant.table.v1', JSON.stringify({extraSeats: 2}));
          localStorage.setItem('ityrant-scan-receiver', 'http://127.0.0.1:9000/receive#' + 'A'.repeat(43));
          localStorage.setItem('ityrant.dev', '1');
        }""")
        analyze(page, ["Sol Ring"])
        table = page.locator("#table-results")
        expect(table.locator(".seat")).to_have_count(1, timeout=25000)

        page.locator("#add-board").click()
        child = page.frame_locator("iframe")
        analyze(child, ["Stony Silence"])
        expect(table.locator(".seat")).to_have_count(2)
        child.locator("#cards").fill("Island")
        expect(child.locator(".stale-note")).to_be_visible()
        expect(table.locator(".seat")).to_have_count(1)
        expect(table).to_contain_text("Player 2 has an updated board.")
        expect(table).not_to_contain_text("Stony Silence")

        page.locator("#cards").fill("Plains")
        expect(page.locator(".stale-note")).to_be_visible()
        expect(table.locator(".seat")).to_have_count(0)
        expect(table).not_to_contain_text("Sol Ring")

        page.locator("#board-more summary").click()
        page.locator("#scan-connection summary").click()
        inputs = {
            "lookup": "Forest", "commander": "Golos", "graveyard": "Island", "known-hand": "Counterspell",
            "life": "30", "hand": "5", "tokens": "Treasure 2", "counters": "Charge 2",
            "api-base": "https://api.example.test", "api-key": "test-key",
            "scan-pair": "http://127.0.0.1:9001/receive#" + "A" * 43,
        }
        for field, value in inputs.items():
            page.locator(f"#{field}").fill(value)
        page.locator("#scan-zone").select_option("graveyard")
        page.locator("#scan-tools summary").click()
        page.locator("#outlines-only").check()
        page.reload()
        for field in ("cards", *inputs):
            expect(page.locator(f"#{field}")).to_have_value("")
        expect(page.locator("#scan-zone")).to_have_value("battlefield")
        expect(page.locator("#outlines-only")).not_to_be_checked()
        expect(page.locator("#other-boards iframe")).to_have_count(0)
        expect(page.locator("#results")).to_contain_text("Scan or type the board")
        expect(table).to_have_text("Analyze a board to rank the table by threat.")
        assert page.evaluate("scrollY === 0 && !document.querySelector('details[open], dialog[open]')")
        page.goto(url)
        expect(page.locator("#api-base")).to_be_hidden()
    finally:
        context.close()


def check_clear_during_analysis(browser, url):
    page = browser.new_page()
    page.route("https://**", lambda route: route.abort())
    shards = "**/data/combos/*.js"
    delayed = []

    def hold_first(route):
        if delayed:
            route.continue_()
        else:
            delayed.append(route)

    page.route(shards, hold_first)
    try:
        page.goto(url)
        page.locator("#cards").fill("Mikaeus, the Unhallowed\nTriskelion")
        with page.expect_response(shards):
            page.locator("#analyze").click()
        held, = delayed
        page.once("dialog", lambda dialog: dialog.accept())
        page.locator("#clear-board").click()
        with page.expect_response(held.request.url):
            held.continue_()
        page.wait_for_function("""() => [...document.querySelectorAll('script[src^="data/combos/"]')].every(script => {
          const shard = parseInt(script.src.split('/').pop(), 16);
          return Array.isArray(window.MTG_COMBO_SHARDS[shard]);
        })""")
        expect(page.locator("#cards")).to_have_value("")
        expect(page.locator("#results .threat-hero")).to_have_count(0)
        expect(page.locator("#combo-details .combo")).to_have_count(0)
        expect(page.locator("#table-results .seat")).to_have_count(0)
        expect(page.locator("#analyze")).to_be_enabled()
    finally:
        page.close()


def main():
    with serve({}) as url, sync_playwright() as playwright:
        url += "/index.html"
        browser = playwright.chromium.launch(channel="msedge")
        try:
            page = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True,
                                    has_touch=True, reduced_motion="reduce")
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.route("https://**", lambda route: route.abort())
            page.goto(url)
            check_results(page)
            assert not errors, errors
            page.close()
            check_refresh_and_stale_table(browser, url)
            check_clear_during_analysis(browser, url)
        finally:
            browser.close()
    print("Combo details, card mechanics, clean refresh, and stale-board checks passed.", flush=True)


if __name__ == "__main__":
    main()
