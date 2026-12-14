// SPDX-License-Identifier: MIT
// Copyright (c) 2024-2026 Debasish C Saha

(function() {
    if (window.__qcalcMdReaderMermaidInit) {
        return;
    }
    window.__qcalcMdReaderMermaidInit = true;

    var mermaidId = 0;

    function initializeMermaid() {
        if (!(window.mermaid && window.mermaid.initialize)) {
            return false;
        }
        window.mermaid.initialize({
            startOnLoad: false,
            securityLevel: 'strict',
            suppressErrorRendering: true,
        });
        return true;
    }

    function restoreDiagramCode(container, source) {
        var pre = document.createElement('pre');
        var code = document.createElement('code');
        code.className = 'language-mermaid';
        code.textContent = source;
        pre.appendChild(code);
        container.replaceWith(pre);
    }

    async function renderMermaidBlocks(root) {
        if (!initializeMermaid()) {
            return;
        }

        var scope = root || document;
        var codeBlocks = Array.from(scope.querySelectorAll('.md-content code.language-mermaid'));

        for (var code of codeBlocks) {
            if (code.dataset.qcalcMermaidProcessed === 'true') {
                continue;
            }
            code.dataset.qcalcMermaidProcessed = 'true';

            var pre = code.closest('pre');
            var source = code.textContent || '';
            var container = document.createElement('div');
            container.className = 'qmd-mermaid';
            container.setAttribute('aria-label', 'Mermaid diagram');

            if (pre) {
                pre.replaceWith(container);
            } else {
                code.replaceWith(container);
            }

            try {
                await window.mermaid.parse(source);
                mermaidId += 1;
                var result = await window.mermaid.render(
                    'qcalc-mermaid-' + mermaidId,
                    source
                );
                container.innerHTML = result.svg;
                container.classList.add('qmd-mermaid-rendered');
            } catch (error) {
                restoreDiagramCode(container, source);
            }
        }
    }

    function runMermaid(root) {
        renderMermaidBlocks(root).catch(function() {
            // Rendering failures are handled as source-code fallbacks.
        });
    }

    document.addEventListener('DOMContentLoaded', function() {
        runMermaid(document);
    });
    if (document.body) {
        document.body.addEventListener('htmx:afterSwap', function(event) {
            runMermaid(event && event.target ? event.target : document);
        });
    }

    window.qmdRenderMermaid = runMermaid;
})();
