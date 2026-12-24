# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
# Responsibility: Run parameter sweeps and collect scalar results or selected table cells.
from qutil import replace_variables, replace_parameter_values
from qvars import qc_gpref as gs
from qcore import is_result_scalar, ResultCells, flatten_tables
from qcore.qd_result import _result_tables


def scalar_results(xpr: str, variable: str, var_vals: list, variation_target: str = 'p', cells: str = ''):
    # imported lazily: eva -> cal_eva -> "from calc import QCals" would otherwise
    # circular-import back into this module while calc/__init__.py is still loading
    # variation target can be 'p' (parameters in a function/calculator) or 'v' (variables in an expression)
    # cells ('Table: Row: Column, ...') picks cells of tabular results as scalar values, see flatten_tables()
    from calculators.all.general import eva

    def filter_scalar(result) -> dict | list | None:
        if is_result_scalar(result):
            return result

        filtered = []
        if isinstance(result, set) or isinstance(result, tuple) or isinstance(result, list):
            for value in result:
                if is_result_scalar(value):
                    filtered.append(value)

            return filtered

        if isinstance(result, dict):
            filtered = ResultCells() if isinstance(result, ResultCells) else {}
            for key, value in result.items():
                if is_result_scalar(value):
                    filtered[key] = value
            if isinstance(result, ResultCells):
                filtered.aliases = {key: names for key, names in result.aliases.items() if key in filtered}
            return filtered

        return None

    failed = 0
    saw_table = False
    last_error = None
    results = []
    xvals = []
    for var_val in var_vals:
        if isinstance(var_val, dict):
            if variation_target == 'p':
                code = replace_parameter_values(xpr, var_val)
            else:  # 'v'
                code = replace_variables(xpr, var_val)
        else:
            if variation_target == 'p':
                code = replace_parameter_values(xpr, {variable: var_val})
            else:  # 'v'
                code = replace_variables(xpr, {variable: str(var_val)})

        try:
            result = eva(code=code)
        except Exception as e:
            failed += 1
            last_error = str(e)
            continue

        if isinstance(result, dict) and set(result) == {'result'} and isinstance(result['result'], str):
            # eva() reports a failed expression as {'result': '<error text>'} instead of raising
            failed += 1
            last_error = result['result']
            continue

        if cells:
            result = flatten_tables(result, cells, range_limit=gs['range_limit'])
        elif _result_tables(result):
            saw_table = True

        sc = filter_scalar(result)
        if isinstance(sc, (dict, list)) and not sc:
            # every field was filtered out (e.g. the expression errored for this
            # trial but eva() returned an error dict/string instead of raising)
            failed += 1
            continue
        if sc is not None:
            if not isinstance(var_val, dict):
                xvals.append(var_val)
            results.append(sc)
        else:
            raise Exception("No scalar results were produced; check the expression")
    if not results:
        if saw_table:
            raise Exception("No scalar results were produced; the expression returned tables, "
                            "specify [Result Cells] to pick table cells")
        if last_error:
            raise Exception(f"No scalar results were produced; the last trial failed: {last_error}")
        raise Exception("No scalar results were produced; check the expression")
    return results, xvals
