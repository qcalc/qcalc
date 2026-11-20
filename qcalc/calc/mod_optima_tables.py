# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha

"""First-class optimization calculators with shared schema/default definitions.

Architecture notes:
- Each optimization model is exposed as its own calculator function and `__info` metadata function.
- Public `table_*` builders are the source of truth for reusable table field metadata and defaults.
- Defaults are surfaced through `schema[field]['initial']` in each `__info` function.
- Calculator function signatures intentionally avoid inline default assignments; UI defaults come
    from `__info` schema only.
"""

import pandas as pd
from qcore import table_columns_validator


_NON_NEGATIVE = {'type': float, 'min': 0}


def _optional(typ, **extra):
    return {'type': typ, 'required': False, **extra}


# QTable schemas shared by the form validators below and by the calculators that read these
# tables. Every column is required (and must be filled) unless it is declared optional.
SUPPLY_SCHEMA = {'Source': str, 'Capacity': float}
DEMAND_SCHEMA = {'Destination': str, 'Demand': float}
SHIP_COST_SCHEMA = {'Source': str, 'Destination': str, 'Cost': float}
AGENTS_SCHEMA = {'Agent': str, 'Capacity': float}
TASKS_SCHEMA = {'Task': str}
ASSIGN_COST_SCHEMA = {'Agent': str, 'Task': str, 'Cost': float}
MATERIAL_DEMAND_SCHEMA = {'Item': str, 'Demand': float}
SUPPLIER_MASTER_SCHEMA = {
    'Supplier': str,
    'Capacity': float,
    'Fixed Cost': float,
    'Min Order': _optional(float, min=0, default=0.0),
    'Risk': _optional(float),
    'Quality': _optional(float),
}
SUPPLIER_ITEM_COST_SCHEMA = {
    'Supplier': str,
    'Item': str,
    'Unit Cost': float,
    'Max Qty': _optional(float),
}
WORKFORCE_STAFF_SCHEMA = {
    'Worker': str,
    'Max Shifts': _NON_NEGATIVE,
    'Cost per Shift': _NON_NEGATIVE,
    'Skills': _optional(str),
}
WORKFORCE_SHIFT_DEMAND_SCHEMA = {
    'Shift': str,
    'Required': _NON_NEGATIVE,
    'Required Skill': _optional(str),
}
PRODINV_ITEM_MASTER_SCHEMA = {
    'Item': str,
    'Initial Inventory': _NON_NEGATIVE,
    'Holding Cost': _NON_NEGATIVE,
    'Backlog Penalty': _NON_NEGATIVE,
}
PRODINV_DEMAND_SCHEMA = {'Period': str, 'Item': str, 'Demand': float}
PRODINV_PRODUCTION_SCHEMA = {
    'Period': str,
    'Item': str,
    'Unit Cost': _NON_NEGATIVE,
    'Max Production': _NON_NEGATIVE,
    'Setup Cost': _optional(float, min=0, default=0.0),
}
SOP_PRODUCT_MASTER_SCHEMA = {
    'Product': str,
    'Opening Inventory': _NON_NEGATIVE,
    'Safety Stock': _NON_NEGATIVE,
    'Production Cost': _NON_NEGATIVE,
    'Holding Cost': _NON_NEGATIVE,
    'Max Production': _NON_NEGATIVE,
    'Backlog Penalty': _NON_NEGATIVE,
    'Setup Cost': _optional(float, min=0, default=0.0),
}
BLEND_MATERIALS_SCHEMA = {
    'Material': str,
    'Unit Cost': _NON_NEGATIVE,
    'Min Qty': _optional(float, min=0, default=0.0),
    'Max Qty': _optional(float, min=0),
}
BLEND_SPECS_SCHEMA = {'Property': str, 'Min %': {'required': False}, 'Max %': {'required': False}}
FERT_NUTRIENTS_SCHEMA = {
    'Nutrient': str,
    'Required': _NON_NEGATIVE,
    'Soil Supply': _optional(float, min=0, default=0.0),
    'Max Supply': _optional(float, min=0),
}
FERT_PRODUCTS_SCHEMA = {
    'Fertilizer': str,
    'Price': _NON_NEGATIVE,
    'Min Qty': _optional(float, min=0, default=0.0),
    'Max Qty': _optional(float, min=0),
}
ITEMS_SCHEMA = {'Item': str, 'Value': float, 'Weight': float, 'Max Qty': _optional(float, default=1.0)}
CAPACITY_OBJECT_SCHEMA = {'Resource': str, 'Available': float, 'Required': float, 'Unit Cost': float}
ROUTING_OBJECT_SCHEMA = {'From': str, 'To': str, 'Cost': float, 'Capacity': float}
PLACEMENT_OBJECT_SCHEMA = {'Entity': str, 'Location': str, 'Score': float, 'Cost': float}
REDUNDANCY_OBJECT_SCHEMA = {'Primary': str, 'Backup': str, 'Coverage %': float, 'Extra Cost': float}
PROJECTS_SCHEMA = {
    'Project': str,
    'Value': float,
    'Cost': float,
    'Resource': _optional(float, default=0.0),
    'Must Do': _optional(float, default=0.0),
}
PROJECT_RULES_SCHEMA = {
    'From': str,
    'To': str,
    'Type': {'cast': lambda v: str(v).strip().lower(), 'choices': ['depends_on', 'excludes']},
}
SOP_DEMAND_SCHEMA = {'Period': str, 'Product': str, 'Demand': float}
SOP_CAPACITY_SCHEMA = {'Period': str, 'Capacity': float}
SOP_OVERTIME_SCHEMA = {'Period': str, 'Overtime Capacity': float, 'Overtime Cost': float}
SOP_PREVIOUS_PLAN_SCHEMA = {'Product': str, 'Period': str, 'Previous Production': float}
SOP_MATERIAL_REQUIREMENTS_SCHEMA = {'Product': str, 'Material': str, 'Qty per Unit': _NON_NEGATIVE}
SOP_SCENARIOS_SCHEMA = {
    'Scenario': str,
    **{f'{name} Multiplier': {'type': float, 'default': 1.0} for name in (
        'Demand', 'Capacity', 'Production Cost', 'Holding Cost', 'Backlog Penalty')},
    **{f'{name} Multiplier': _optional(float, default=1.0) for name in (
        'Opening Inventory', 'Safety Stock', 'Setup Cost')},
}


def supplier_attribute(supplier_master, column, option):
    """Return ``{supplier: value}`` for an optional supplier_master column that a constraint needs."""
    if column not in supplier_master.columns:
        raise Exception(f"supplier_master must include '{column}' when {option} is used")
    values = supplier_master.to_map('Supplier', column)
    if None in values.values():
        raise Exception(f"supplier_master '{column}' must be filled for every supplier when {option} is used")
    return values


def field_show_zero():
    return {
        'type': 'checkbox',
        'initial': False,
        'help_text': 'Show zero-valued decisions in output',
    }


def table_blend_materials(field_name):
    return {
        'initial': pd.DataFrame({
            'Material': ['A', 'B', 'C'],
            'Unit Cost': [0.50, 0.35, 0.70],
            'Min Qty': [0, 0, 0],
            'Max Qty': [400, None, None],
            'Protein %': [30, 15, 40],
            'Fiber %': [2, 4, 8],
        }),
        'validators': [table_columns_validator(field_name, schema=BLEND_MATERIALS_SCHEMA)],
        'help_text': (
            'Material table with Unit Cost, optional Min Qty/Max Qty, and one column per property '
            '(for example Protein %, Fiber %, Moisture %).'
        ),
    }


def table_blend_specs(field_name):
    return {
        # Generic use: product-level property constraints.
        # Enter percentages as whole percent (e.g., 20) or fraction (e.g., 0.20).
        'initial': pd.DataFrame({
            'Property': ['Protein', 'Fiber'],
            'Min %': [20, None],
            'Max %': [None, 5],
        }),
        'validators': [table_columns_validator(field_name, schema=BLEND_SPECS_SCHEMA)],
        'help_text': (
            "Specification table with Property, Min %, Max %. "
            "Property names must match blend_materials property columns (ignoring trailing '%'). "
            "Percent entries are interpreted as whole-percent values (for example 20 means 20%, 0.5 means 0.5%)."
        ),
    }


def table_fert_nutrients(field_name):
    # Generic use: per-nutrient requirement with optional soil credit and upper limit.
    # Example use: crop NPK recommendation, animal ration targets.
    return {
        'initial': pd.DataFrame({
            'Nutrient': ['N', 'P2O5', 'K2O'],
            'Required': [100, 50, 40],
            'Soil Supply': [0, 0, 0],
            'Max Supply': [150, 80, 60],
        }),
        'validators': [table_columns_validator(field_name, schema=FERT_NUTRIENTS_SCHEMA)],
        'help_text': (
            'Crop nutrient table in quantity per area unit. Required is the crop recommendation; optional Soil Supply '
            'is the agronomic credit from soil or manure; optional Max Supply caps the nutrient the fertilizers may supply.'
        ),
    }


def table_fert_products(field_name):
    # Generic use: priced products with one nutrient-content column (in %) per nutrient.
    return {
        'initial': pd.DataFrame({
            'Fertilizer': ['Urea', 'TSP', 'MOP', 'DAP'],
            'Price': [0.40, 0.50, 0.35, 0.60],
            'Min Qty': [0, 0, 0, 0],
            'Max Qty': [250, 150, 150, 200],
            'N %': [46, 0, 0, 18],
            'P2O5 %': [0, 46, 0, 46],
            'K2O %': [0, 0, 60, 0],
        }),
        'validators': [table_columns_validator(field_name, schema=FERT_PRODUCTS_SCHEMA)],
        'help_text': (
            'Fertilizer table with Price per quantity unit, optional Min Qty/Max Qty (quantity per area unit), and one '
            'content column in % per nutrient (for example N %, P2O5 %, K2O %, S %). Use actual product specifications. '
            'Default prices are rough USD per kg and should be replaced with local prices.'
        ),
    }


def table_supply(field_name):
    # Generic use: resource/source capacity limits for allocation or flow models.
    # Example use: plant capacity, warehouse stock, server throughput caps.
    return {
        'initial': pd.DataFrame({'Source': ['P1', 'P2'], 'Capacity': [100, 125]}),
        'validators': [table_columns_validator(field_name, schema=SUPPLY_SCHEMA)],
        'help_text': 'Source capacity table. Capacity must use the same quantity unit basis as demand and flow decisions.',
    }


def table_demand(field_name):
    # Generic use: required demand or workload targets that must be met.
    # Example use: customer orders, department demand, service request volume.
    return {
        'initial': pd.DataFrame({'Destination': ['C1', 'C2', 'C3'], 'Demand': [25, 95, 80]}),
        'validators': [table_columns_validator(field_name, schema=DEMAND_SCHEMA)],
        'help_text': 'Demand table by destination. Demand must use the same quantity unit basis as supply capacity and flow decisions.',
    }


def table_ship_cost(field_name):
    # Generic use: pairwise variable cost matrix between source and destination nodes.
    # Example use: shipping cost, transfer latency penalty, energy loss cost.
    return {
        'initial': pd.DataFrame({
            'Source': ['P1', 'P1', 'P1', 'P2', 'P2', 'P2'],
            'Destination': ['C1', 'C2', 'C3', 'C1', 'C2', 'C3'],
            'Cost': [250, 325, 445, 275, 260, 460],
        }),
        'validators': [table_columns_validator(field_name, schema=SHIP_COST_SCHEMA)],
        'help_text': 'Shipping cost per unit flow for each Source-Destination pair. Cost is interpreted per one quantity unit.',
    }


def table_agents(field_name):
    # Generic use: assignable resources with per-resource capacity constraints.
    # Example use: workers, machines, support teams, compute nodes.
    return {
        'initial': pd.DataFrame({'Agent': ['A1', 'A2', 'A3'], 'Capacity': [1, 1, 1]}),
        'validators': [table_columns_validator(field_name, schema=AGENTS_SCHEMA)],
        'help_text': 'Agent capacity table. Capacity is maximum number of tasks assignable to each agent.',
    }


def table_tasks(field_name):
    # Generic use: work items or targets that need one-to-one assignment.
    # Example use: jobs, tickets, inspection points, deployment tasks.
    return {
        'initial': pd.DataFrame({'Task': ['T1', 'T2', 'T3']}),
        'validators': [table_columns_validator(field_name, schema=TASKS_SCHEMA)],
        'help_text': 'Task list. Each task requires exactly one assignment in the standard assignment model.',
    }


def table_assign_cost(field_name):
    # Generic use: assignment cost matrix from each resource to each work item.
    # Example use: labor cost, completion time, risk score, travel burden.
    return {
        'initial': pd.DataFrame({
            'Agent': ['A1', 'A1', 'A1', 'A2', 'A2', 'A2', 'A3', 'A3', 'A3'],
            'Task': ['T1', 'T2', 'T3', 'T1', 'T2', 'T3', 'T1', 'T2', 'T3'],
            'Cost': [14, 5, 8, 2, 12, 6, 7, 8, 3],
        }),
        'validators': [table_columns_validator(field_name, schema=ASSIGN_COST_SCHEMA)],
        'help_text': 'Assignment cost per Agent-Task pair. Cost is compared across feasible assignment combinations.',
    }


def table_items(field_name):
    # Generic use: candidate options with value, weight, and optional quantity cap.
    # Example use: product mix, project portfolio, feature selection, cargo loading.
    return {
        'initial': pd.DataFrame({
            'Item': ['I1', 'I2', 'I3', 'I4'],
            'Value': [12, 10, 20, 15],
            'Weight': [2, 1, 3, 2],
            'Max Qty': [1, 1, 1, 1],
        }),
        'validators': [table_columns_validator(field_name, schema=ITEMS_SCHEMA)],
        'help_text': 'Item table with Value and Weight per unit item. Weight is resource consumption per unit and must match capacity_limit units.',
    }


_PROFILE_DEFAULTS = {
    'supplier_selection': {
        'items': ['I1', 'I2', 'I3'],
    },
    'sop': {
        'items': ['RM1', 'RM2', 'RM3'],
    },
}


def _get_profile_defaults(profile, data):
    profile_key = str(profile).lower()
    profile_data = _PROFILE_DEFAULTS.get(profile_key, {})
    return profile_data.get(data, [])


def table_material_demand(field_name, profile='supplier_selection', **kwargs):
    # Generic use: per-item demand requirement that procurement must satisfy.
    # Example use: raw material plans, SKU replenishment, component needs.
    # Backward compatibility: allow older call sites using context=...
    if kwargs.get('context') is not None:
        profile = kwargs['context']
    items = _get_profile_defaults(profile, 'items')
    return {
        'initial': pd.DataFrame({
            'Item': items,
            'Demand': [100, 80, 60],
        }),
        'validators': [table_columns_validator(field_name, schema=MATERIAL_DEMAND_SCHEMA)],
        'help_text': 'Item demand quantities. Demand units should match supplier capacities and supplier-item Max Qty units.',
    }


def table_supplier_master(field_name):
    # Generic use: provider attributes including capacity and fixed activation cost.
    # Example use: supplier onboarding cost, contractor retainers, service tiers.
    return {
        'initial': pd.DataFrame({
            'Supplier': ['S1', 'S2', 'S3'],
            'Capacity': [180, 160, 140],
            'Fixed Cost': [500, 650, 450],
            'Min Order': [0, 0, 0],
            'Risk': [4, 7, 3],
            'Quality': [82, 75, 88],
        }),
        'validators': [table_columns_validator(field_name, schema=SUPPLIER_MASTER_SCHEMA)],
        'help_text': (
            "Supplier attributes table. Capacity uses the same quantity units as item demand. "
            "Fixed Cost is per selected supplier. Optional Risk/Quality values use user-defined scales; "
            "set min/max thresholds using the same scales."
        ),
    }


def table_supplier_item_cost(field_name, profile='supplier_selection', **kwargs):
    # Generic use: provider-item variable cost table with optional pairwise max limit.
    # Example use: contract pricing grids, lane rates, source-specific unit costs.
    # Backward compatibility: allow older call sites using context=...
    if kwargs.get('context') is not None:
        profile = kwargs['context']
    items = _get_profile_defaults(profile, 'items')
    suppliers = ['S1', 'S2', 'S3']
    unit_cost_map = {
        'S1': [11, 13, 12],
        'S2': [10, 14, 13],
        'S3': [12, 12, 11],
    }
    max_qty_map = {
        'S1': [100, 80, 60],
        'S2': [100, 80, 60],
        'S3': [100, 80, 60],
    }
    rows = []
    for supplier in suppliers:
        for idx, item in enumerate(items):
            rows.append({
                'Supplier': supplier,
                'Item': item,
                'Unit Cost': unit_cost_map[supplier][idx],
                'Max Qty': max_qty_map[supplier][idx],
            })

    return {
        'initial': pd.DataFrame(rows),
        'validators': [table_columns_validator(field_name, schema=SUPPLIER_ITEM_COST_SCHEMA)],
        'help_text': 'Supplier-item variable cost table. Unit Cost is cost per one quantity unit; Max Qty uses the same quantity basis as demand.',
    }


def table_capacity_object(field_name):
    # Generic use: capacity planning table balancing available and required quantities.
    # Example use: production lines, staffing blocks, cloud quota envelopes.
    return {
        'initial': pd.DataFrame({
            'Resource': ['R1', 'R2', 'R3'],
            'Available': [120, 95, 80],
            'Required': [70, 60, 50],
            'Unit Cost': [5, 6, 7],
        }),
        'validators': [table_columns_validator(field_name, schema=CAPACITY_OBJECT_SCHEMA)],
        'help_text': 'Resource table. Available and Required must use the same quantity units. Unit Cost is per one quantity unit.',
    }


def table_routing_object(field_name):
    # Generic use: route graph edges with movement cost and optional capacity.
    # Example use: logistics lanes, network links, workflow transfer paths.
    return {
        'initial': pd.DataFrame({
            'From': ['N1', 'N1', 'N2', 'N2', 'N3'],
            'To': ['N2', 'N3', 'N3', 'N4', 'N4'],
            'Cost': [4, 7, 3, 6, 2],
            'Capacity': [100, 80, 90, 70, 110],
        }),
        'validators': [table_columns_validator(field_name, schema=ROUTING_OBJECT_SCHEMA)],
        'help_text': 'Route edge table. Capacity must use the same units as demand_qty. Cost is per one unit of routed flow.',
    }


def table_placement_object(field_name):
    # Generic use: entity-to-location placement scoring/cost matrix.
    # Example use: VM-to-host assignment, SKU-to-bin slotting, team-to-site placement.
    return {
        'initial': pd.DataFrame({
            'Entity': ['E1', 'E1', 'E2', 'E2', 'E3', 'E3'],
            'Location': ['L1', 'L2', 'L1', 'L2', 'L1', 'L2'],
            'Score': [9, 7, 8, 6, 7, 9],
            'Cost': [5, 4, 6, 3, 4, 5],
        }),
        'validators': [table_columns_validator(field_name, schema=PLACEMENT_OBJECT_SCHEMA)],
        'help_text': 'Table of entity-location options with score and cost.',
    }


def table_redundancy_object(field_name):
    # Generic use: primary/backup pairing inputs with resilience and cost factors.
    # Example use: failover design, supplier backup plans, spare-capacity strategy.
    return {
        'initial': pd.DataFrame({
            'Primary': ['P1', 'P2', 'P3'],
            'Backup': ['B1', 'B2', 'B3'],
            'Coverage %': [99.0, 97.5, 98.8],
            'Extra Cost': [12, 9, 11],
        }),
        'validators': [table_columns_validator(field_name, schema=REDUNDANCY_OBJECT_SCHEMA)],
        'help_text': 'Primary-backup options with Coverage % and Extra Cost. Coverage % uses percent scale (0-100).',
    }


def table_projects(field_name):
    # Generic use: project candidate table with value, cost, and optional resource usage.
    # Example use: capex pipeline, feature roadmap, portfolio intake decisions.
    return {
        'initial': pd.DataFrame({
            'Project': ['P1', 'P2', 'P3', 'P4', 'P5'],
            'Value': [180, 130, 170, 115, 90],
            'Cost': [95, 75, 100, 55, 45],
            'Resource': [5, 4, 6, 3, 2],
            'Must Do': [0, 0, 0, 0, 0],
        }),
        'validators': [table_columns_validator(field_name, schema=PROJECTS_SCHEMA)],
        'help_text': 'Project table with Project, Value, Cost and optional Resource, Must Do columns.',
    }


def table_project_rules(field_name):
    # Generic use: relation rules between project pairs.
    # Type supports 'depends_on' and 'excludes'.
    return {
        'initial': pd.DataFrame({
            'From': ['P3', 'P2'],
            'To': ['P1', 'P4'],
            'Type': ['depends_on', 'excludes'],
        }),
        'validators': [table_columns_validator(field_name, schema=PROJECT_RULES_SCHEMA)],
        'help_text': "Optional relation rules: Type in {'depends_on', 'excludes'}.",
    }


def table_workforce_staff(field_name):
    # Generic use: available workers with assignment limits and per-shift cost.
    # Optional Skills uses comma-separated tags for skill-constrained shifts.
    return {
        'initial': pd.DataFrame({
            'Worker': ['W1', 'W2', 'W3', 'W4'],
            'Max Shifts': [3, 2, 2, 1],
            'Cost per Shift': [100, 90, 95, 110],
            'Skills': ['packing,forklift', 'packing', 'quality', 'forklift,quality'],
        }),
        'validators': [table_columns_validator(field_name, schema=WORKFORCE_STAFF_SCHEMA)],
        'help_text': 'Worker table with max shifts, cost per shift, and optional comma-separated skills.',
    }


def table_workforce_shift_demand(field_name):
    # Generic use: required staffing per shift with optional required skill.
    return {
        'initial': pd.DataFrame({
            'Shift': ['Day-1', 'Day-2', 'Night-1'],
            'Required': [2, 2, 1],
            'Required Skill': ['packing', '', 'quality'],
        }),
        'validators': [table_columns_validator(field_name, schema=WORKFORCE_SHIFT_DEMAND_SCHEMA)],
        'help_text': "Shift demand table with required headcount/assignments and optional 'Required Skill'. Required should generally be integer-valued.",
    }


def table_prodinv_item_master(field_name):
    # Generic use: item-level inventory economics.
    return {
        'initial': pd.DataFrame({
            'Item': ['A', 'B'],
            'Initial Inventory': [20, 10],
            'Holding Cost': [1.5, 1.0],
            'Backlog Penalty': [12, 10],
        }),
        'validators': [table_columns_validator(field_name, schema=PRODINV_ITEM_MASTER_SCHEMA)],
        'help_text': 'Item economics table. Initial Inventory uses the same quantity units as Demand and Max Production. Holding Cost and Backlog Penalty are per one quantity unit.',
    }


def table_prodinv_demand(field_name):
    # Generic use: period demand by item.
    return {
        'initial': pd.DataFrame({
            'Period': ['1', '1', '2', '2', '3', '3'],
            'Item': ['A', 'B', 'A', 'B', 'A', 'B'],
            'Demand': [50, 45, 55, 40, 60, 50],
        }),
        'validators': [table_columns_validator(field_name, schema=PRODINV_DEMAND_SCHEMA)],
        'help_text': 'Period-wise demand by item. Demand units should match Initial Inventory and Max Production units.',
    }


def table_prodinv_production(field_name):
    # Generic use: period production economics and capacity by item.
    return {
        'initial': pd.DataFrame({
            'Period': ['1', '1', '2', '2', '3', '3'],
            'Item': ['A', 'B', 'A', 'B', 'A', 'B'],
            'Unit Cost': [7.0, 6.5, 7.2, 6.6, 7.4, 6.8],
            'Max Production': [65, 55, 65, 55, 70, 60],
            'Setup Cost': [20, 15, 20, 15, 20, 15],
        }),
        'validators': [table_columns_validator(field_name, schema=PRODINV_PRODUCTION_SCHEMA)],
        'help_text': 'Period-item production table. Max Production uses same quantity units as demand/inventory; Unit Cost is per one quantity unit.',
    }


def table_sop_product_master(field_name):
    # Generic use: product planning economics and per-product bounds for S&OP.
    return {
        'initial': pd.DataFrame({
            'Product': ['A', 'B', 'C'],
            'Opening Inventory': [20, 10, 15],
            'Safety Stock': [5, 4, 6],
            'Production Cost': [7.0, 6.5, 7.5],
            'Holding Cost': [1.4, 1.0, 1.2],
            'Max Production': [65, 55, 60],
            'Backlog Penalty': [12, 10, 14],
            'Setup Cost': [20, 15, 18],
        }),
        'validators': [table_columns_validator(field_name, schema=SOP_PRODUCT_MASTER_SCHEMA)],
        'help_text': (
            'Product planning table with opening inventory, safety stock, production cost, holding cost, '
            'max production, and backlog penalty. Setup Cost is optional and used only when positive.'
        ),
    }


def table_sop_demand(field_name):
    # Generic use: period demand by product.
    return {
        'initial': pd.DataFrame({
            'Period': ['1', '1', '2', '2', '3', '3'],
            'Product': ['A', 'B', 'A', 'B', 'A', 'B'],
            'Demand': [50, 45, 55, 40, 60, 50],
        }),
        'validators': [table_columns_validator(field_name, schema=SOP_DEMAND_SCHEMA)],
        'help_text': 'Period-wise demand by product. Demand units should match Opening Inventory and Max Production units.',
    }


def table_sop_capacity(field_name):
    # Generic use: period capacity limit for the aggregate production plan.
    return {
        'initial': pd.DataFrame({
            'Period': ['1', '2', '3'],
            'Capacity': [120, 115, 125],
        }),
        'validators': [table_columns_validator(field_name, schema=SOP_CAPACITY_SCHEMA)],
        'help_text': 'Production capacity table for each period. Capacity must use the same quantity basis as product production.',
    }


def table_sop_overtime(field_name):
    # Generic use: optional extra production capacity and per-unit overtime cost by period.
    return {
        'initial': pd.DataFrame({
            'Period': ['1', '2', '3'],
            'Overtime Capacity': [0, 0, 0],
            'Overtime Cost': [0, 0, 0],
        }),
        'validators': [table_columns_validator(field_name, schema=SOP_OVERTIME_SCHEMA)],
        'help_text': 'Optional overtime capacity table for extra production by period. Overtime Capacity uses the same quantity basis as product production.',
    }


def table_sop_previous_plan(field_name):
    # Generic use: previous approved production plan used for stability penalties.
    return {
        'initial': pd.DataFrame({
            'Period': ['1', '1', '1', '2', '2', '2', '3', '3', '3'],
            'Product': ['A', 'B', 'C', 'A', 'B', 'C', 'A', 'B', 'C'],
            'Previous Production': [48, 44, 40, 52, 41, 43, 58, 49, 47],
        }),
        'validators': [table_columns_validator(field_name, schema=SOP_PREVIOUS_PLAN_SCHEMA)],
        'help_text': 'Optional previous approved production plan. Previous Production uses the same quantity basis as Production.',
    }


def table_sop_material_requirements(field_name):
    # Generic use: product-to-material consumption coefficients for BOM-driven procurement.
    return {
        'initial': pd.DataFrame({
            'Product': ['A', 'A', 'B', 'B', 'C', 'C'],
            'Material': ['RM1', 'RM2', 'RM1', 'RM3', 'RM2', 'RM3'],
            'Qty per Unit': [1.2, 0.4, 1.0, 0.8, 0.6, 1.1],
        }),
        'validators': [table_columns_validator(field_name, schema=SOP_MATERIAL_REQUIREMENTS_SCHEMA)],
        'help_text': (
            'Bill-of-materials / material-requirement table. Qty per Unit is the amount of each Material consumed per one unit of Product production.'
        ),
    }


def table_sop_scenarios(field_name):
    # Generic use: scenario multipliers for built-in S&OP reruns.
    return {
        'initial': pd.DataFrame({
            'Scenario': ['Base', 'Demand +10%', 'Demand -10%', 'Capacity -10%'],
            'Demand Multiplier': [1.0, 1.1, 0.9, 1.0],
            'Capacity Multiplier': [1.0, 1.0, 1.0, 0.9],
            'Production Cost Multiplier': [1.0, 1.0, 1.0, 1.0],
            'Holding Cost Multiplier': [1.0, 1.0, 1.0, 1.0],
            'Backlog Penalty Multiplier': [1.0, 1.0, 1.0, 1.0],
        }),
        'validators': [table_columns_validator(field_name, schema=SOP_SCENARIOS_SCHEMA)],
        'help_text': 'Scenario table used to rerun the same S&OP model under demand/capacity/cost multipliers.',
    }


POULTRY_INGREDIENTS_SCHEMA = {
    'Ingredient': str,
    'Price': _NON_NEGATIVE,
    'Min Qty': _optional(float, min=0, default=0.0),
    'Max Qty': _optional(float, min=0),
}
POULTRY_NUTRIENT_SPECS_SCHEMA = {
    'Nutrient': str,
    'Min': _optional(float, min=0, default=0.0),
    'Max': _optional(float, min=0),
}


def table_poultry_ingredients(field_name):
    # Generic use: priced feed ingredients with one nutrient content column
    # (in % or per quantity unit) per nutrient.
    # Example use: least-cost poultry/livestock ration formulation.
    return {
        'initial': pd.DataFrame({
            'Ingredient': ['Maize (Corn)', 'Soybean Meal 48%', 'Rice Bran', 'Fish Meal 60%',
                           'Limestone', 'Dicalcium Phosphate', 'Salt', 'L-Lysine HCl',
                           'DL-Methionine', 'Soybean Oil'],
            'Price': [0.25, 0.45, 0.18, 1.10, 0.08, 0.50, 0.10, 2.20, 5.50, 1.20],
            'Min Qty': [0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
            'Max Qty': [70, 40, 20, 10, 8, 6, 3, 2, 1, 5],
            'Crude Protein %': [9.0, 48.0, 13.0, 62.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
            'ME kcal/kg': [3350, 2400, 2100, 2800, 0, 0, 0, 0, 0, 8500],
            'Calcium %': [0.02, 0.28, 0.06, 5.50, 34.0, 22.0, 0.0, 0.0, 0.0, 0.0],
            'Phosphorus %': [0.26, 0.65, 0.90, 3.00, 0.0, 18.5, 0.0, 0.0, 0.0, 0.0],
            'Lysine %': [0.26, 3.00, 0.60, 5.20, 0.0, 0.0, 0.0, 78.0, 0.0, 0.0],
            'Methionine %': [0.19, 0.65, 0.22, 1.80, 0.0, 0.0, 0.0, 0.0, 99.0, 0.0],
            'Crude Fiber %': [2.5, 3.5, 13.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
        }),
        'validators': [table_columns_validator(field_name, schema=POULTRY_INGREDIENTS_SCHEMA)],
        'help_text': (
            'Feed ingredient table with Price per quantity unit, optional Min Qty/Max Qty, and one '
            'nutrient content column per nutrient. Columns ending in % are treated as percentages of '
            'the ingredient (for example Crude Protein %); all other columns are absolute amounts per '
            'quantity unit (for example ME kcal/kg). A nutrient row matches a content column when the '
            'names are equal or one is a prefix of the other (for example nutrient "Calcium" matches '
            'column "Calcium %"). Default prices are rough USD per kg and should be replaced with '
            'local prices.'
        ),
    }


def table_poultry_nutrients(field_name):
    # Generic use: nutrient specification for a complete feed, expressed as minimum
    # and optional maximum concentration (or amount per quantity unit) in the mix.
    # Example use: poultry ration nutrient targets (broiler starter shown below).
    return {
        'initial': pd.DataFrame({
            'Nutrient': ['Crude Protein', 'ME', 'Calcium', 'Phosphorus', 'Lysine',
                         'Methionine', 'Crude Fiber'],
            'Min': [20.0, 2850.0, 0.90, 0.60, 1.10, 0.50, 0.0],
            'Max': [9999, 9999, 1.20, 1.00, 9999, 9999, 5.0],
        }),
        'validators': [table_columns_validator(field_name, schema=POULTRY_NUTRIENT_SPECS_SCHEMA)],
        'help_text': (
            'Nutrient specification for the complete feed. Min is the required minimum; Max is an '
            'optional upper limit (for example maximum crude fiber). Values match the ingredient '
            'content columns: percentages for columns ending in %, amount per quantity unit '
            'otherwise (for example ME kcal/kg).'
        ),
    }
