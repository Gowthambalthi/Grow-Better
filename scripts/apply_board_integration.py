with open('public/board.html', 'r', encoding='utf-8') as f:
    board_text = f.read()

with open('data/exact_view_strategies.html', 'r', encoding='utf-8') as f:
    strat_text = f.read()

# Ensure view-strategies has style="display:none;width:100%;"
if '<div id="view-strategies" class="app-view">' in strat_text:
    strat_text = strat_text.replace(
        '<div id="view-strategies" class="app-view">',
        '<section class="view app-view" id="view-strategies" style="display:none;width:100%;">'
    )
    if '</div><!-- /#view-strategies -->' in strat_text:
        strat_text = strat_text.replace('</div><!-- /#view-strategies -->', '</section><!-- /#view-strategies -->')

# 1. Add table min-width CSS
css_target = """    [data-theme="dark"] .holdings-table td {
      border-color: var(--card-border) !important;
    }"""

css_repl = """    [data-theme="dark"] .holdings-table td {
      border-color: var(--card-border) !important;
    }
    .holdings-table {
      min-width: 960px !important;
      white-space: nowrap !important;
    }
    .holdings-table th, .holdings-table td {
      white-space: nowrap !important;
    }"""

if css_target in board_text:
    board_text = board_text.replace(css_target, css_repl)

# 2. Insert sidebar nav item for strategies
sidebar_target = """<a class="nav-item" href="#portfolio" data-nav="portfolio" id="navItemPortfolio">"""
sidebar_repl = """<a class="nav-item active" href="#strategies" data-nav="strategies" id="navItemStrategies">
          <svg class="nav-icon" viewBox="0 0 24 24"><path d="M8 21h8M12 17v4M6 4h12v5a6 6 0 0 1-12 0V4Z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/><path d="M6 5H3v3a3 3 0 0 0 3 3M18 5h3v3a3 3 0 0 1-3 3" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>
          <span>Strategies &amp; Showdown</span>
        </a>
        <a class="nav-item" href="#portfolio" data-nav="portfolio" id="navItemPortfolio">"""

assert sidebar_target in board_text, "sidebar_target not found"
board_text = board_text.replace(sidebar_target, sidebar_repl, 1)

# 3. Insert view-strategies markup right before view-portfolio
port_view_target = """      <!-- PORTFOLIO VIEW -->
      <section class="view" id="view-portfolio" style="display:none;width:100%;">"""

port_view_repl = f"""      <!-- STRATEGIES VIEW (DEFAULT) -->
{strat_text}

      <!-- PORTFOLIO VIEW -->
      <section class="view" id="view-portfolio" style="display:none;width:100%;">"""

assert port_view_target in board_text, "port_view_target not found"
board_text = board_text.replace(port_view_target, port_view_repl, 1)

# 4. Update VIEWS array and switchView
views_target = "var VIEWS = ['portfolio', 'orders', 'positions', 'stock-holdings', 'smart-money', 'individual-family', 'foreign-funds', 'alerts', 'settings'];"
views_repl = "var VIEWS = ['strategies', 'portfolio', 'orders', 'positions', 'stock-holdings', 'smart-money', 'individual-family', 'foreign-funds', 'alerts', 'settings'];"

assert views_target in board_text, "views_target not found"
board_text = board_text.replace(views_target, views_repl, 1)

switch_target = """function switchView(viewName) {
    var target = (VIEWS.indexOf(viewName) !== -1) ? viewName : 'portfolio';

    var viewElements = {
      'portfolio': document.getElementById('view-portfolio'),"""

switch_repl = """function switchView(viewName) {
    var target = (VIEWS.indexOf(viewName) !== -1) ? viewName : 'strategies';

    var viewElements = {
      'strategies': document.getElementById('view-strategies'),
      'portfolio': document.getElementById('view-portfolio'),"""

assert switch_target in board_text, "switch_target not found"
board_text = board_text.replace(switch_target, switch_repl, 1)

# 5. Update handleHash to default to strategies
find_str = "switchView('portfolio');"
# In handleHash:
idx_hh = board_text.find("function handleHash()")
if idx_hh != -1:
    idx_end = board_text.find("window.addEventListener('hashchange'", idx_hh)
    hh_block = board_text[idx_hh:idx_end]
    hh_block_new = hh_block.replace("switchView('portfolio')", "switchView('strategies')")
    board_text = board_text[:idx_hh] + hh_block_new + board_text[idx_end:]

with open('public/board.html', 'w', encoding='utf-8') as f:
    f.write(board_text)

print("Successfully reintegrated board.html!")
