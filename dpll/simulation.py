"""Connect DPLL1 modules and advance them in circuit event order."""

from .blocks.bbpd import Bbpd
from .blocks.dco import Dco
from .blocks.divider import Divider
from .blocks.dlf import Dlf
from .blocks.mode_control import Mode, ModeController
from .blocks.retimer import Retimer
from .blocks.sar_adc import SarAdc
from .blocks.tvc import Tvc
from .config import Config
from .events import (
    AdcResult, BbpdDecision, ControlUpdate, DividerEdge, FeedbackEdge,
    OscillatorEdge, ReferenceEdge, SarBitDone, TvcResult,
)
from .recorder import EventLog, RunRecorder
from .reference import ReferenceClock
from .results import SimulationResult
from .scheduler import EventQueue


def simulate(config: Config, *, event_log: EventLog = EventLog.ALL) -> SimulationResult:
    """Run a nonlinear DPLL1 transient including the last configured reference edge."""
    config.validate()
    reference = ReferenceClock(config.reference)
    dco = Dco(config.dco)
    divider = Divider(config.divider)
    retimer = Retimer(config.retimer)
    bbpd = Bbpd(config.bbpd)
    tvc = Tvc(config.tvc)
    sar = SarAdc(config.sar)
    dlf = Dlf(config.dlf)
    controller = ModeController(config.mode)

    queue = EventQueue()
    queue.push(reference.edge_at(0), dco.next_edge())
    stop_time_s = reference.edge_at(config.samples - 1).time_s
    recorder = RunRecorder(event_log, controller.mode)

    for event in queue.until(stop_time_s):
        match event:
            case OscillatorEdge():
                next_edge = dco.consume_edge(event)
                if next_edge is None:
                    continue
                feedback_edge = retimer.sample(event.time_s)
                divider_edge = divider.on_oscillator_edge(event)
                queue.push(next_edge, feedback_edge, divider_edge)
            case DividerEdge():
                retimer.latch_divider()
            case ReferenceEdge() | FeedbackEdge():
                if isinstance(event, ReferenceEdge):
                    queue.push(reference.edge_at(event.reference_index + 1))
                queue.push(
                    bbpd.accept(event),
                    tvc.accept(event) if controller.mode is Mode.TRACKING else None,
                )
            case BbpdDecision():
                # The current pair keeps its path. A mode change applies to the next pair.
                if controller.mode is Mode.ACQUISITION:
                    queue.push(dlf.start(event))
                controller.update_mode(event.in_dead_zone)
            case TvcResult():
                event = tvc.complete(event.time_s)
                queue.push(sar.start(event))
            case SarBitDone():
                queue.push(sar.decide(event))
            case AdcResult():
                # This measurement started in tracking, even if the mode has since changed.
                sar.begin_reset(event.time_s)
                tvc.begin_reset(event.time_s)
                queue.push(dlf.start(event))
            case ControlUpdate():
                dlf.commit(event)
                queue.push(dco.apply(event.time_s, event.control_code))

        recorder.record(event, dco, dlf, controller.mode)

    return SimulationResult.from_recorder(config, recorder)
