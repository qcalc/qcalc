# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
# Responsibility: Render Markdown and source code as HTML with math and diagram support.

import re

import markdown
from bs4 import BeautifulSoup
from django.utils.html import escape
from django.templatetags.static import static


def md_math_script():
    # without these inserts, the math rendering for $..$ and $$...$$ will not work correctly
    # however other Markdown features will still work correctly without this insert
    return f"""
<link href="{static('vendor/katex/0.11.1/katex.min.css')}" rel="stylesheet" type="text/css">
<script src="{static('vendor/katex/0.11.1/katex.min.js')}"></script>
<script src="{static('vendor/katex/0.11.1/contrib/mathtex-script-type.min.js')}"></script>
<script>
(function() {{
    if (window.__qcalcMdReaderMathInit) {{
        return;
    }}
    window.__qcalcMdReaderMathInit = true;

    function renderMathScripts(root) {{
        if (!window.katex || !root) {{
            return;
        }}

        root.querySelectorAll('script[type^="math/tex"]').forEach(function(script) {{
            var tex = script.textContent || '';
            var display = script.type.indexOf('mode=display') !== -1;
            var node = document.createElement(display ? 'div' : 'span');
            if (display) {{
                node.className = 'equation';
            }}
            katex.render(tex, node, {{displayMode: display, throwOnError: false}});
            script.replaceWith(node);
        }});
    }}

    function renderAllMarkdownMath() {{
        document.querySelectorAll('.md-content').forEach(renderMathScripts);
    }}

    document.addEventListener('DOMContentLoaded', renderAllMarkdownMath);
    document.body.addEventListener('htmx:afterSwap', renderAllMarkdownMath);
}})();
</script>
"""


def md_mermaid_script():
    """Load Mermaid and process fenced Mermaid diagrams after Markdown swaps."""
    return f"""
<script src="{static('vendor/mermaid/12.4.1/mermaid.min.js')}"></script>
<script src="{static('qsite/js/qmermaid.js')}"></script>
"""


# 'toc' adds slug ids to headings (e.g. #1-getting-started) so in-doc TOC/bookmark links resolve
# 'sane_lists' preserves explicit ordered-list numbering (start=...) when blocks (like math)
# split list items into separate <ol> sections during parsing.
MARKDOWN_EXTENSIONS = extensions = ['extra', 'fenced_code', 'tables', 'mdx_math', 'toc', 'sane_lists']
MARKDOWN_CONFIGS = {
    'mdx_math': {
        'enable_dollar_delimiter': True,
    }
}


def _github_slugger():
    """GitHub/IDE-style heading slugs, so generated TOC links resolve: 'A — B' -> 'a--b',
    duplicates -> 'x', 'x-1', 'x-2' (Python-Markdown's default gives 'a-b' and 'x_1')."""
    seen = {}

    def slugify(value, separator='-'):
        slug = re.sub(r'[^\w\- ]', '', value.strip().lower()).replace(' ', separator)
        count = seen.get(slug, 0)
        seen[slug] = count + 1
        return slug if not count else f'{slug}{separator}{count}'

    return slugify


"""
extra:  footnotes, abbreviations, and definition lists
fenced_code: multiline code blocks by wrapping them in three backticks (```) instead of forcing a four-space indentation.
tables: standard data grids using traditional pipe and dash separators (| and -).
mdx_math: Intercepts math syntax (like $ .. $ and $$ .. $$) so LaTeX math equations can be prepared for browser rendering.
toc: to generate a dynamic, hyperlinked Table of Contents.
sane_lists: keeps explicit ordered-list numbering instead of restarting at 1 for each split block.
"""


def md2html(md_text: str, *, in_container=False, pre_wrap=False):
    """Convert Markdown text to HTML for a calculator result.

    qcalc's standard extensions support tables, fenced code, math, and other
    common Markdown features. Set ``in_container=True`` to wrap the result in
    qcalc's content container, and ``pre_wrap=True`` to preserve line breaks in
    that container.
    """
    html = markdown.markdown(
        md_text,
        extensions=MARKDOWN_EXTENSIONS,
        extension_configs={**MARKDOWN_CONFIGS, 'toc': {'slugify': _github_slugger()}},
        output_format='html',
    )
    if not in_container:
        return html
    wrapper_class = 'md-content md-pre-wrap' if pre_wrap else 'md-content'
    return f'<div class="{wrapper_class}">{html}</div>'


_MARKDOWN_CODE_PATTERN = re.compile(
    r'(```[^\n]*\n.*?^```[ \t]*$|`[^`\n]+`)',
    re.MULTILINE | re.DOTALL,
)


def code2html(code: str, lang: str, *, in_container: bool = True, pre_wrap: bool = False):
    """Display source code as formatted HTML with syntax highlighting.

    ``code`` is the source text and ``lang`` is its language, such as
    ``'python'``. By default the result is wrapped in qcalc's content container;
    set ``in_container=False`` for the code HTML alone or ``pre_wrap=True`` to
    preserve line breaks in the container.
    """
    fence = '`' * max(3, max((len(m) for m in re.findall(r'`+', code)), default=0) + 1)
    return md2html(
        f'{fence}{lang}\n{code.strip(chr(10))}\n{fence}',
        in_container=in_container,
        pre_wrap=pre_wrap,
    )


def escape_markdown(md_text):
    """Escape raw HTML in prose without double-escaping Markdown code."""
    parts = _MARKDOWN_CODE_PATTERN.split(str(md_text))
    return ''.join(
        part if index % 2 else str(escape(part))
        for index, part in enumerate(parts)
    )


def wrap_md_images(html: str):
    soup = BeautifulSoup(html, 'html.parser')

    for image in soup.find_all('img', src=True):
        if image.find_parent(class_='qmd-img-wrapper'):
            continue
        wrapper = soup.new_tag('span')
        wrapper['class'] = 'qmd-img-wrapper'
        image.insert_before(wrapper)
        wrapper.append(image.extract())

    return str(soup)
