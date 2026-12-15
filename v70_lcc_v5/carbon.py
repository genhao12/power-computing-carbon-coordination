# -*- coding: utf-8 -*-
"""Carbon emission flow (CEF) and green-attribute flow for the IEEE 14-bus case.

The implementation follows the proportional-sharing carbon emission flow model of
Chen et al. (C-OPF, arXiv:2308.03240, §II-B/D and Appendix A):

    P_C w = r_G,      P_C = diag(P_in) - P_B
    P_in[i]  = local generation + imports measured at the receiving end
    P_B[r,s] = receiving-end import power of the branch s -> r
    r_G[i]   = sum_gamma * P_g at bus i
    w[i]     = nodal carbon intensity (tCO2/MWh)

Branch flows can be supplied either by a DC power-flow solution (lossless) or by
an AC power-flow solution (with losses; the sender end / receiver end are
identified from the two-end active injections).  In the AC case the loss carbon
flow `w_sender * P_loss` is attributed to the grid operator (Scope 2) and the
conservation check includes it.

The same machinery is reused for green-attribute flow: replacing generator
carbon injections by accepted renewable injections yields the nodal green
concentration, from which the hourly green matching rate of each data centre is
computed (proportional-sharing attribution, not a certificate/virtual trade).
"""
from __future__ import annotations

import numpy as np


def dc_branch_flows(net, injections_mw):
    """Lossless DC branch flows (MW) for a bus net-injection vector (MW)."""
    inj = np.asarray(injections_mw, dtype=float).copy()
    inj[0] -= inj.sum()          # slack absorbs the imbalance (lossless: sum -> 0)
    return net.ptdf_matrix() @ inj


def attribute_flow(net, source_by_bus, load_by_bus, pf, pt, generation_by_bus,
                   tolerance=1e-6):
    """Proportional-sharing attribution of a conserved quantity over the network.

    Parameters
    ----------
    net : Network
    source_by_bus : array (nbus,) -- quantity injection at each bus
                    (e.g. carbon rate tCO2/h or green MW at the bus)
    load_by_bus : array (nbus,) -- load withdrawal at each bus (MW)
    pf, pt : array (nbranch,) -- active power injection into each branch at the
             from / to ends (MW); pf + pt = branch loss >= 0.
    generation_by_bus : array (nbus,) -- total physical generation at each bus
             (conventional + renewable, MW).  It defines the power inflow of the
             proportional-sharing pool; ``source_by_bus`` defines the attributed
             quantity (carbon rate or green MW).

    Returns
    -------
    dict with nodal concentration ``w`` (source quantity / MWh), load withdrawal
    attributed quantity ``load_attributed`` (source quantity per hour), branch
    sending/receiving flows, loss quantity, and a conservation residual.
    """
    source = np.asarray(source_by_bus, dtype=float)
    load = np.asarray(load_by_bus, dtype=float)
    gen = np.asarray(generation_by_bus, dtype=float)
    pf = np.asarray(pf, dtype=float)
    pt = np.asarray(pt, dtype=float)
    if source.shape != (net.nbus,) or load.shape != (net.nbus,) or gen.shape != (net.nbus,):
        raise ValueError("source/load/generation vectors must have nbus entries")

    pin = gen.copy()                    # total physical inflow: generation + imports
    p_b = np.zeros((net.nbus, net.nbus))
    p_send_total = np.zeros(net.nbranch)
    p_recv_total = np.zeros(net.nbranch)
    loss_total = np.zeros(net.nbranch)
    sender_of = np.zeros(net.nbranch, dtype=int)
    for l in range(net.nbranch):
        f, t = net.f[l], net.t[l]
        # identify sending / receiving end from the two-end injections
        if pf[l] >= pt[l]:
            s, r = f, t
            p_send = pf[l]
            p_recv = -pt[l]
        else:
            s, r = t, f
            p_send = pt[l]
            p_recv = -pf[l]
        loss = p_send - p_recv
        if loss < -tolerance:
            raise ValueError("negative branch loss on branch %d: %r" % (l + 1, loss))
        loss = max(loss, 0.0)
        p_send = max(p_send, 0.0)
        p_recv = max(p_recv, 0.0)
        sender_of[l] = s
        p_send_total[l] = p_send
        p_recv_total[l] = p_recv
        loss_total[l] = loss
        if p_recv > tolerance:
            pin[r] += p_recv
            p_b[r, s] += p_recv
    p_c = np.diag(pin) - p_b
    # rows without any inflow have zero concentration; regularise them.
    zero_rows = pin < 1e-9
    rhs = source.copy()
    p_c_reg = p_c.copy()
    for i in np.where(zero_rows)[0]:
        p_c_reg[i, :] = 0.0
        p_c_reg[i, i] = 1.0
        rhs[i] = 0.0
    try:
        w = np.linalg.solve(p_c_reg, rhs)
    except np.linalg.LinAlgError:
        w, *_ = np.linalg.lstsq(p_c_reg, rhs, rcond=None)
    w = np.where(zero_rows, 0.0, w)

    load_attributed = w * load
    loss_attributed = w[sender_of] * loss_total
    total_source = float(source.sum())
    total_load = float(load_attributed.sum())
    total_loss = float(loss_attributed.sum())
    denom = max(abs(total_source), 1e-9)
    residual = total_source - total_load - total_loss
    cond = float(np.linalg.cond(p_c_reg)) if p_c_reg.size else 1.0
    return {
        "w": w,
        "load_attributed": load_attributed,
        "loss_attributed": loss_attributed,
        "total_source": total_source,
        "total_load": total_load,
        "total_loss": total_loss,
        "conservation_residual": float(residual),
        "conservation_rel_error": float(abs(residual) / denom),
        "matrix_condition": cond,
        "branch_send_mw": p_send_total,
        "branch_recv_mw": p_recv_total,
        "branch_loss_mw": loss_total,
        "p_in": pin,
        "p_c": p_c,
    }


def carbon_emission_flow(net, pg, gen_bus, emission_factors, ren_bus_mw,
                         load_bus_mw, pf=None, pt=None, dc_injections_mw=None):
    """Compute nodal carbon intensities and load carbon responsibility.

    ``pg`` (MW) is the generator dispatch, ``gen_bus`` the bus index of each
    generator, ``emission_factors`` the corresponding tCO2/MWh factors.
    Branch flows come either from ``pf``/``pt`` (AC two-end injections) or from a
    lossless DC flow derived from ``dc_injections_mw``.
    """
    gen_bus = np.asarray(gen_bus, dtype=int)
    pg = np.asarray(pg, dtype=float)
    ef = np.asarray(emission_factors, dtype=float)
    ren = np.asarray(ren_bus_mw, dtype=float)
    load = np.asarray(load_bus_mw, dtype=float)
    source = np.zeros(net.nbus)
    np.add.at(source, gen_bus, ef * pg)
    injections = np.zeros(net.nbus)
    np.add.at(injections, gen_bus, pg)
    injections += ren
    injections -= load
    if pf is None or pt is None:
        if dc_injections_mw is not None:
            injections = np.asarray(dc_injections_mw, dtype=float)
        flows = dc_branch_flows(net, injections)
        pf = flows
        pt = -flows
    generation_by_bus = np.zeros(net.nbus)
    np.add.at(generation_by_bus, gen_bus, pg)
    generation_by_bus += ren
    result = attribute_flow(net, source, load, pf, pt, generation_by_bus)
    result["total_emissions"] = float((ef * pg).sum())       # tCO2/h
    result["emission_factor_by_gen"] = ef
    result["generation_mw_by_gen"] = pg
    return result


def green_attribute_flow(net, ren_bus_mw, load_bus_mw, gen_bus_mw_by_bus,
                         pf=None, pt=None):
    """Proportional-sharing green attribute flow.

    ``ren_bus_mw`` is accepted renewable injection; ``gen_bus_mw_by_bus`` is total
    generation by bus (renewable + conventional) used for the power-flow
    injections; branch flows are passed in or computed from the DC power flow.
    """
    ren = np.asarray(ren_bus_mw, dtype=float)
    load = np.asarray(load_bus_mw, dtype=float)
    gen = np.asarray(gen_bus_mw_by_bus, dtype=float)
    if pf is None or pt is None:
        flows = dc_branch_flows(net, gen + ren - load)
        pf = flows
        pt = -flows
    result = attribute_flow(net, ren.copy(), load, pf, pt, gen + ren)
    result["total_green_mwh_per_h"] = float(ren.sum())
    return result


def hourly_green_matching(result, dc_load_by_bus):
    """Data-centre hourly green matching rate from a green attribute-flow result."""
    dc = np.asarray(dc_load_by_bus, dtype=float)
    green_dc = result["w"] * dc
    total_dc = float(dc.sum())
    rate = float(green_dc.sum() / total_dc) if total_dc > 1e-9 else 0.0
    return green_dc, rate

