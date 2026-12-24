# Responsibility: Assemble application services and initialize calculator catalogs and search indexes.
from .mod_cache import (QMem, QPref, QCache, QTemp, QKeep, QSave, QIO, QData,
                        QRam, QMeta, QFav, QCalAlias, QMyCalAI, QOpenAIChat)
from .mod_cutil import ancestors, get_help_path
from .mod_db import QInput
import qcore
from .mod_head import *
from .mod_init import *
# mfunc
from .mod_openai import *
from .qcatalog.mod_qcals import QCals
from .qcatalog.mod_scope import SearchScope
from .qcatalog.mod_pubcals import PubCals
from .mod_sandbox import CalcSandbox
from .qcatalog.mod_qty_catalog import QtyCatalog
# mod_qcals_security
from .mod_qjson import *
from .mod_currency import *
from .mod_redis import *
from .mod_redis_act import *
from .mod_result import scalar_results
from .qcatalog.mod_ucals import UCals
from .qcatalog.mod_whoosh import QSearch, print_search_result, search_result_nodes
from .mod_shared_data import (
    publish_shared_dataset,
    get_shared_dataset,
)
from .mod_cost import (
    QCost,
    default_rate_schedule,
    save_rates,
    load_rates,
)
from .mod_optima_core import solver
from .mod_optima_tables import *
from .mod_equation_solver import *
from .mod_input_fields import *
from .mod_calculator import *

import os
import signal
import logging
from qapi import qlib_dict, _qapis

calc_dict = {
    # 'QCals': QCals, 'UCals': UCals, 'QFav': QFav,
    'call': QCals.addr,
    'QResults': qcore.QResults,
    'CalculatorDefinition': CalculatorDefinition,
}

logger = logging.getLogger(__name__)


def qapis():
    """Formally exposed qCalc functions"""
    return set(_qapis()) | set(calc_dict)


def _shutdown_current_process(exit_code=1):
    """Request a process-level shutdown even when called from a worker thread."""
    try:
        os.kill(os.getpid(), signal.SIGTERM)
    except Exception:
        # Hard fallback when signal delivery is unavailable.
        os._exit(exit_code)


def create_standard_cataog_from_packages():
    # UCals.initialize()
    QCals.package_contents('calculators.all', 'all', extend=False)
    # | use extend=false only once
    # QCals.qfunc_dict.update(dict(inspect.getmembers(math, inspect.isbuiltin)))  # ok but covered by asteval
    pylib_dict = {**qlib_dict, **calc_dict}
    QCals.qfunc_dict.update(pylib_dict)  # ok

    # | Extend Ctalog : Add Pacakge
    QCals.package_contents('calculators.ext', 'ext', extend=True)
    # | use extend=false only once, admin_name = catalg_name+name_separator+admin_folder, demo_name=<same rule>
    QCals.create_catalog_calc()

    QtyCatalog.build()
    logger.info(f'*** Standard Catalog Created')


def create_public_catalog_from_db():
    PubCals.scan()
    PubCals.build_catalog()
    logger.info(f'*** Public Catalog Created')


def build_search_index():
    QSearch('m', True)


def w2_initialize_py_catalog_once_per_worker():
    create_standard_cataog_from_packages()  # | Read python modules
    logger.info(f'*** STAGE W.2: w2_initialize_py_catalog_once_per_worker() completed')


def w3_initialize_db_catalog_once_per_worker():
    # accessing the database during app initialization is discouraged
    # avoid executing queries in AppConfig.ready()
    if not StdJson.initialized:
        StdJson.w1_load_json_once_per_worker()
    if not hasattr(QCals, 'calc_root'):
        w2_initialize_py_catalog_once_per_worker()
    create_public_catalog_from_db()  # | Accessing the database
    build_search_index()  # | based on both pacakage based and db based catalog
    get_super_user()  # | Accessing the database
    logger.info(f'*** STAGE W.3: w3_initialize_db_catalog_once_per_worker() completed')
