// qCalc live form interaction
(function() {
    if (window.__qcalc_InteractiveBootstrapped) {
        return;
    }
    window.__qcalc_InteractiveBootstrapped = true;

    const TOK_FORM_PREFIX = 'form-';
    const TOK_OUTPUT_PREFIX = '#output-part-';

    function updateInteractiveButton(button, enabled) {
        var icon = button.querySelector('i');
        if (icon) {
            icon.classList.toggle('icon-switch', enabled);
            icon.classList.toggle('icon-switch22', !enabled);
        }
        button.setAttribute('aria-pressed', enabled ? 'true' : 'false');
        button.classList.toggle('active', enabled);
    }

    function updateInteractiveTarget(form, enabled) {
        var cid = form.id.replace(TOK_FORM_PREFIX, '');
        form.setAttribute('data-interactive', 'true');
        form.setAttribute('hx-sync', 'this:replace');
        form.setAttribute('hx-target', TOK_OUTPUT_PREFIX + cid);
        form.setAttribute('hx-swap', 'outerHTML');
        if (window.htmx) {
            htmx.process(form);
        }
    }

    window.qcalc_ToggleInteractive = function(button) {
        var form = button ? button.closest('form') : null;
        if (!form) {
            return;
        }

        var enabled = form.dataset.interactiveEnabled !== 'true';
        form.dataset.interactiveEnabled = enabled ? 'true' : 'false';
        updateInteractiveTarget(form, enabled);
        updateInteractiveButton(button, enabled);
        if (window.QCalcActions && window.QCalcActions.updateExtra) {
            window.QCalcActions.updateExtra(form.id.replace(TOK_FORM_PREFIX, ''), {
                interactive_enabled: enabled ? '1' : '0'
            });
        }

        if (!enabled && form.qcalcCancelInteractive) {
            form.qcalcCancelInteractive();
        }
    };

    function resolveForm(formOrElemOrCid) {
        if (typeof formOrElemOrCid === 'string') {
            return document.getElementById(TOK_FORM_PREFIX + formOrElemOrCid);
        }
        if (formOrElemOrCid && formOrElemOrCid.tagName === 'FORM') {
            return formOrElemOrCid;
        }
        return null;
    }

    window.qcalc_InitInteractive = function(formOrElemOrCid) {
        var form = resolveForm(formOrElemOrCid);
        if (!form || form.dataset.interactive !== 'true'
            || form.dataset.interactiveInitialized === '1') {
            return;
        }

        form.dataset.interactiveInitialized = '1';
        var toggleButton = form.querySelector('[id^="interactive-"]');
        var interactiveEnabled = !toggleButton
            || toggleButton.getAttribute('aria-pressed') !== 'false';
        form.dataset.interactiveEnabled = interactiveEnabled ? 'true' : 'false';
        if (toggleButton) {
            updateInteractiveButton(toggleButton, interactiveEnabled);
        }
        var timer = null;

        function isInputTableEvent(event) {
            var target = event.target;
            return target.closest(
                'table.table-in, .table-responsive.table-in, '
                + '[data-interactive-ignore="true"], .tabulator, '
                + '.tabulator-cell, .tabulator-editor, .tabulator-popup-container'
            ) !== null;
        }

        function cancelPendingCalculation() {
            clearTimeout(timer);
            timer = null;
        }

        form.qcalcSuspendInteractive = function() {
            cancelPendingCalculation();
            form.dataset.interactiveEnabled = 'false';
        };

        form.qcalcResumeInteractive = function() {
            form.dataset.interactiveEnabled = 'true';
        };

        function isSelect2Control(target) {
            return target.matches('select.select2-hidden-accessible, select.select2');
        }

        function isTextLikeControl(target) {
            if (target.matches('textarea')) {
                return true;
            }
            if (!target.matches('input:not([type="hidden"])')) {
                return false;
            }
            return !target.matches(
                '[type="button"], [type="checkbox"], [type="file"], '
                + '[type="image"], [type="radio"], [type="range"], '
                + '[type="reset"], [type="submit"]'
            );
        }

        function controlValue(control) {
            if (control.matches('select[multiple]')) {
                return Array.from(control.selectedOptions).map(function(option) {
                    return option.value;
                }).join('\u001f');
            }
            return control.value;
        }

        var latestReload = null;
        var reloadSwapped = false;

        function canCalculate() {
            // With hx-sync="this:replace", an automatic submit could abort the reload
            // and calculate with stale inputs. Wait for the rebuilt form to settle.
            return !latestReload && form.dataset.interactiveEnabled === 'true';
        }

        // Table Update runs immediately; ordinary edits use the same guard after debounce.
        function calculateNow() {
            cancelPendingCalculation();
            if (!canCalculate()) {
                return;
            }
            var calculateButton = form.querySelector('button[type="submit"]');
            if (calculateButton && !calculateButton.disabled) {
                // marker lets CSS delay the spinner (500ms) for this code-triggered run only
                form.classList.add('qcalc-auto-calc');
                calculateButton.click();
            }
        }

        function scheduleCalculation() {
            if (canCalculate()) {
                clearTimeout(timer);
                timer = setTimeout(calculateNow, 300);
            }
        }

        form.qcalcCalculateNow = calculateNow;
        form.qcalcCancelInteractive = cancelPendingCalculation;
        form.addEventListener('submit', cancelPendingCalculation, true);

        // Only the latest reload may calculate, using the rebuilt controls.
        form.addEventListener('htmx:beforeSend', function(event) {
            var detail = event.detail;
            if (detail.requestConfig.qcalcReload) {
                cancelPendingCalculation();
                latestReload = detail.xhr;
                reloadSwapped = false;
                // This form swaps immediately, but settles later. If no swap occurred
                // (abort, error, 204 or cancelled swap), afterSettle won't release the guard.
                // Check identity so an older request cannot unlock a newer reload.
                detail.xhr.addEventListener('loadend', function() {
                    if (latestReload === this && !reloadSwapped) {
                        latestReload = null;
                    }
                }, { once: true });
            }
        });
        form.addEventListener('htmx:afterSwap', function(event) {
            if (event.detail.target === form && event.detail.xhr === latestReload) {
                reloadSwapped = true;
            }
        });
        form.addEventListener('htmx:afterSettle', function(event) {
            var detail = event.detail;
            if (detail.target !== form || !latestReload || detail.xhr !== latestReload) {
                return;
            }
            latestReload = null;
            if (detail.xhr.status === 200) {
                scheduleCalculation();
            }
        });

        form.addEventListener('htmx:afterRequest', function() {
            form.classList.remove('qcalc-auto-calc');
        });
        // a real user click always shows the spinner
        form.addEventListener('click', function(event) {
            if (event.isTrusted) {
                form.classList.remove('qcalc-auto-calc');
            }
        }, true);

        form.addEventListener('focusout', function(event) {
            if (isInputTableEvent(event)) {
                cancelPendingCalculation();
            } else if (isTextLikeControl(event.target)
                && event.target.dataset.interactiveInitialValue !== controlValue(event.target)) {
                scheduleCalculation();
            }
        });
        form.addEventListener('change', function(event) {
            if (isInputTableEvent(event)) {
                cancelPendingCalculation();
            } else if (!isSelect2Control(event.target)
                && event.target.matches('input:not([type="hidden"]), select')) {
                scheduleCalculation();
            }
        });
        form.addEventListener('focusin', function(event) {
            if (isInputTableEvent(event)) {
                cancelPendingCalculation();
            } else if (isTextLikeControl(event.target)) {
                event.target.dataset.interactiveInitialValue = controlValue(event.target);
            }
        });

        if (window.jQuery) {
            $(form).on(
                'select2:select.qcalcInteractive '
                + 'select2:clear.qcalcInteractive select2:unselect.qcalcInteractive',
                'select',
                function(event) {
                    if (!isInputTableEvent(event)) {
                        scheduleCalculation();
                    }
                }
            );
        }
    };

    function initInteractiveForms(root) {
        var scope = root || document;
        var forms = scope.querySelectorAll
            ? scope.querySelectorAll('form[data-interactive="true"]') : [];
        forms.forEach(window.qcalc_InitInteractive);
        if (scope.matches && scope.matches('form[data-interactive="true"]')) {
            window.qcalc_InitInteractive(scope);
        }
    }

    document.addEventListener('DOMContentLoaded', function() {
        initInteractiveForms(document);
    });

    document.body.addEventListener('htmx:afterSwap', function(event) {
        initInteractiveForms(event.detail && event.detail.target);
    });
})();
