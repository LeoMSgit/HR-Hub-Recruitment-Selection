"""CSS global do portal.

Parte da Central de RH (v0.23 modular). Extraído do central_rh_v22.py sem mudar o comportamento.
Os nomes dos outros módulos (funções, constantes, dados em memória) são compartilhados pelo
carregador do main.py — por isso aparecem aqui sem import. Veja main.py.
"""
# flake8: noqa: F821
import asyncio
import csv
import io
import os
import re
import secrets
import sys
import time
from pathlib import Path
from datetime import date, datetime, timedelta
from fastapi.responses import FileResponse, RedirectResponse, Response
from nicegui import app, background_tasks, run, ui
import db
# =====================================================================
# Estilo
# =====================================================================
CSS = '''
<style>
body{background:#f5f6fb;color:#1f1d3a;font-family:"Segoe UI",system-ui,sans-serif}
.card{background:#fff;border:1px solid #e6e8f0;border-radius:12px}
.muted{color:#6b6a85}
.link{color:#4f46e5;cursor:pointer;font-size:13px}
.link:hover{text-decoration:underline}
.pill{display:inline-flex;align-items:center;gap:6px;padding:2px 8px;border-radius:4px;font-size:12px;white-space:nowrap}
.dot{width:8px;height:8px;border-radius:50%;display:inline-block}
.icbox{width:46px;height:46px;border-radius:10px;display:grid;place-items:center;flex-shrink:0}
.num{width:38px;height:38px;border-radius:50%;display:grid;place-items:center;font-weight:600}
.th{font-size:12px;font-weight:600;background:#f7f7fb;padding:10px;color:#45435e}
.td{padding:10px;font-size:14px;border-bottom:1px solid #f0f1f6;display:flex;align-items:center}
.rowsel .td{background:#f1f0fd}
.row-hover:hover .td{background:#f8f8fd}
.tag{background:#eef0f7;border-radius:4px;padding:2px 8px;font-size:12px;margin:4px 4px 0 0;display:inline-block}
.av{width:34px;height:34px;border-radius:50%;color:#fff;display:grid;place-items:center;font-weight:600;font-size:13px;flex-shrink:0}
.kcol{background:#f3f4f9;border-radius:10px;padding:8px;min-height:440px;transition:background .15s}
.kcol:hover{background:#eceefa}
.kcard{cursor:grab}
.kcard:active{cursor:grabbing}
.nav-item{display:flex;align-items:center;gap:12px;height:42px;padding:0 10px 0 12px;margin:2px 4px;border-radius:8px;color:#1f1d3a;cursor:pointer;border-left:3px solid transparent;transition:background .12s}
.nav-item:hover{background:#f5f4fe}
.nav-ic{font-size:20px;width:22px;min-width:22px;color:#6b6a85}
.nav-lbl{font-size:14px;line-height:1.2;flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.nav-item{box-sizing:border-box;min-width:0}
.q-drawer .q-scrollarea__container{overflow-x:hidden!important}
.q-drawer .q-scrollarea__content{width:100%!important;max-width:100%!important}
.sub-badge{flex-shrink:0;background:#eef0f7;color:#45435e;font-size:11px;font-weight:600;min-width:22px;height:20px;padding:0 6px;border-radius:10px;display:grid;place-items:center;line-height:1}
.nav-badge{flex-shrink:0;background:#e53935;color:#fff;font-size:11px;font-weight:600;min-width:22px;height:20px;padding:0 6px;border-radius:10px;display:grid;place-items:center;line-height:1}
.nav-on{background:#eef0ff!important;color:#4f46e5!important;font-weight:600;border-left-color:#4f46e5}
.nav-on .nav-ic{color:#4f46e5}
.nav-sec{font-size:11px;font-weight:600;letter-spacing:.06em;color:#8a89a3;padding:14px 16px 4px}
.kpi-on{outline:2px solid #4f46e5;outline-offset:-2px}
.kpi{transition:box-shadow .15s,transform .15s;cursor:pointer}
.kpi:hover{box-shadow:0 4px 14px rgba(79,70,229,.10);transform:translateY(-1px)}
.etapa-btn{border-radius:10px;cursor:pointer;padding:6px 2px}
.etapa-btn:hover{background:#f5f4fe}
.barra{height:10px;border-radius:5px;background:#6366f1}
</style>
'''
