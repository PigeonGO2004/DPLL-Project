from dataclasses import replace
import json
from math import nextafter
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import warnings

from dpll import EventLog, load_config, simulate
from dpll.blocks.bbpd import Bbpd
from dpll.blocks.dco import Dco
from dpll.blocks.divider import Divider
from dpll.blocks.dlf import Dlf
from dpll.blocks.mode_control import Mode, ModeController
from dpll.blocks.retimer import Retimer
from dpll.blocks.sar_adc import SarAdc
from dpll.blocks.tvc import Tvc
from dpll.events import (
    AdcResult, BbpdDecision, ControlUpdate, FeedbackEdge, ReferenceEdge,
    SarBitDone, TvcResult,
)
from dpll.reporting import save_results
from dpll.results import analyze_lock
from dpll.scheduler import EventQueue


class CircuitTests(unittest.TestCase):
    def setUp(self):
        self.config = load_config()

    def test_queue_keeps_fifo_for_exact_ties(self):
        queue = EventQueue()
        first = ReferenceEdge(1e-9, 1)
        second = FeedbackEdge(1e-9)
        earlier = FeedbackEdge(0)
        later = ReferenceEdge(2e-9, 2)
        queue.push(first, second, earlier, later)
        self.assertEqual(list(queue.until(1e-9)), [earlier, first, second])
        self.assertEqual(list(queue.until(2e-9)), [later])

    def test_dco_applies_mid_cycle_and_invalidates_old_edge(self):
        dco = Dco(self.config.dco)
        edge = dco.consume_edge(dco.next_edge())
        change_time_s = edge.time_s / 2
        phase = dco.phase_at(change_time_s)
        changed_edge = dco.apply(change_time_s, 10)
        self.assertEqual(dco.phase_at(change_time_s), phase)
        self.assertLess(changed_edge.time_s, edge.time_s)
        self.assertIsNone(dco.consume_edge(edge))
        self.assertEqual(dco.consume_edge(changed_edge).edge_index, 2)

    def test_retimer_waits_for_dco_edge(self):
        dco_edge = Dco(self.config.dco).next_edge()
        divider = Divider(self.config.divider)
        divider_edge = divider.on_oscillator_edge(dco_edge)
        self.assertEqual(divider_edge.time_s, self.config.divider.propagation_delay_s)
        retimer = Retimer(self.config.retimer)
        self.assertIsNone(retimer.sample(dco_edge.time_s))
        retimer.latch_divider()
        next_dco_s = 1 / self.config.dco.free_running_hz
        self.assertEqual(
            retimer.sample(next_dco_s).time_s,
            next_dco_s + self.config.retimer.clock_to_output_delay_s,
        )
        self.assertIsNone(retimer.sample(2 * next_dco_s))

    def test_divider_initial_count_is_independent_of_dco_cycle_number(self):
        for phase in (0.25, 1.25):
            for initial_count in (0, 2, 4):
                with self.subTest(phase=phase, count=initial_count):
                    dco = Dco(replace(self.config.dco, initial_phase_cycles=phase))
                    divider = Divider(replace(self.config.divider, initial_count=initial_count))
                    pulse_indices = []
                    for i in range(10):
                        edge = dco.next_edge()
                        dco.consume_edge(edge)
                        if divider.on_oscillator_edge(edge) is not None:
                            pulse_indices.append(i)
                    self.assertEqual(pulse_indices, [initial_count, initial_count + 5])

    def test_bbpd_keeps_first_edge_and_rearms_at_reset_boundary(self):
        bbpd = Bbpd(self.config.bbpd)
        dz = self.config.bbpd.dead_zone_s
        self.assertIsNone(bbpd.accept(ReferenceEdge(0, 0)))
        self.assertIsNone(bbpd.accept(ReferenceEdge(dz / 2, 1)))
        first = bbpd.accept(FeedbackEdge(dz))
        self.assertEqual(first.reference_index, 0)
        self.assertEqual(first.reference_time_s, 0)
        self.assertTrue(first.out_bit)
        self.assertFalse(first.in_dead_zone)
        with self.assertWarnsRegex(RuntimeWarning, "BBPD ignored REF_EDGE"):
            self.assertIsNone(bbpd.accept(ReferenceEdge(first.time_s, 2)))
        release_s = first.time_s + self.config.bbpd.reset_pulse_s
        self.assertIsNone(bbpd.accept(FeedbackEdge(release_s)))
        second = bbpd.accept(ReferenceEdge(release_s + dz / 2, 3))
        self.assertFalse(second.out_bit)
        self.assertTrue(second.in_dead_zone)

    def test_tvc_completes_from_first_edge_and_preserves_sar_bit_timing(self):
        tvc = Tvc(self.config.tvc)
        adc = SarAdc(self.config.sar)
        completion = tvc.accept(FeedbackEdge(0))
        self.assertIsInstance(completion, TvcResult)
        self.assertEqual(completion.time_s, self.config.tvc.measurement_window_s)
        self.assertIsNone(completion.voltage_v)
        reference = ReferenceEdge(20e-12, 1)
        self.assertIsNone(tvc.accept(reference))
        sample = tvc.complete(completion.time_s)
        self.assertEqual(sample.time_s, completion.time_s)
        self.assertFalse(sample.out_of_range)
        self.assertEqual(sample.reference_index, reference.reference_index)
        self.assertEqual(sample.time_error_s, -reference.time_s)
        self.assertEqual(sample.voltage_v, -0.016)
        with self.assertWarnsRegex(RuntimeWarning, "TVC ignored REF_EDGE"):
            self.assertIsNone(tvc.accept(ReferenceEdge(sample.time_s, 2)))
        bit = adc.start(sample)
        with self.assertRaisesRegex(RuntimeError, "while busy"):
            adc.start(sample)
        previous_time_s = sample.time_s + self.config.sar.start_delay_s
        for index, delay_s in enumerate(self.config.sar.bit_delays_s, start=1):
            self.assertIsInstance(bit, SarBitDone)
            self.assertEqual(bit.bit_position, self.config.sar.bits - index)
            self.assertEqual(bit.time_s, previous_time_s + delay_s)
            previous_time_s = bit.time_s
            bit = adc.decide(bit)
        self.assertIsInstance(bit, AdcResult)
        self.assertEqual(bit.signed_code, -16)
        self.assertEqual(bit.time_s, previous_time_s + self.config.sar.output_delay_s)
        with self.assertRaisesRegex(RuntimeError, "while busy"):
            adc.start(sample)
        adc.begin_reset(bit.time_s)
        tvc.begin_reset(bit.time_s)
        adc_ready_s = bit.time_s + self.config.sar.reset_duration_s
        tvc_ready_s = bit.time_s + self.config.tvc.reset_duration_s
        for time_s in (bit.time_s, nextafter(adc_ready_s, 0)):
            with self.assertRaisesRegex(RuntimeError, "SAR timing conflict"):
                adc.start(replace(sample, time_s=time_s))
        for time_s in (bit.time_s, nextafter(tvc_ready_s, 0)):
            with self.assertWarnsRegex(RuntimeWarning, "TVC ignored REF_EDGE.*during reset"):
                self.assertIsNone(tvc.accept(ReferenceEdge(time_s, 2)))
        adc.start(replace(sample, time_s=adc_ready_s))
        next_completion = tvc.accept(ReferenceEdge(tvc_ready_s, 2))
        self.assertIsNone(tvc.accept(FeedbackEdge(tvc_ready_s)))
        self.assertEqual(tvc.complete(next_completion.time_s).reference_index, 2)

    def test_tvc_clips_at_both_time_limits_and_preserves_missing_edge(self):
        window_s = self.config.tvc.measurement_window_s
        for first, late, sign in (
            (ReferenceEdge(0, 3), FeedbackEdge(2 * window_s), 1),
            (FeedbackEdge(0), ReferenceEdge(2 * window_s, 3), -1),
        ):
            with self.subTest(first=first):
                tvc = Tvc(self.config.tvc)
                completion = tvc.accept(first)
                self.assertIsInstance(completion, TvcResult)
                self.assertEqual(completion.time_s, first.time_s + window_s)
                sample = tvc.complete(completion.time_s)
                self.assertEqual(sample.time_s, completion.time_s)
                self.assertTrue(sample.out_of_range)
                self.assertEqual(sample.time_error_s, sign * window_s)
                self.assertEqual(sample.voltage_v, sign * window_s * self.config.tvc.gain_v_per_second)
                if sign > 0:
                    self.assertEqual(sample.reference_index, 3)
                    self.assertIsNone(sample.feedback_time_s)
                else:
                    self.assertIsNone(sample.reference_index)
                    self.assertIsNone(sample.reference_time_s)
                with self.assertWarnsRegex(RuntimeWarning, f"TVC ignored {late.kind}"):
                    self.assertIsNone(tvc.accept(late))

    def test_dlf_commits_shared_integer_state_at_completion(self):
        dlf = Dlf(self.config.dlf)
        coarse = dlf.start(BbpdDecision(0, 0, 0, 0, True, True))
        self.assertEqual(dlf.integral_code, 0)
        with self.assertRaisesRegex(RuntimeError, "while busy"):
            dlf.start(AdcResult(0, 1, 1, 65))
        dlf.commit(coarse)
        update = dlf.start(AdcResult(5e-9, 1, -1, 63))
        self.assertFalse(update.overflow)
        self.assertEqual(update.time_s, 5e-9 + self.config.dlf.tracking.compute_delay_s)
        self.assertEqual(dlf.filter_word, 800)
        dlf.commit(update)
        self.assertEqual((dlf.integral_code, dlf.filter_word, update.control_code), (31, 15, 3))

    def test_dlf_wraps_each_signed_adder_independently(self):
        gains = replace(self.config.dlf.acquisition, kp=1, ki=1)
        for initial, error, expected_i, expected_word, overflow in (
            (5, 1, 6, 7, False),
            (-6, -1, -7, -8, False),
            (7, 1, -8, -7, True),
            (-8, -1, 7, 6, True),
            (6, 1, 7, -8, True),
            (-7, -1, -8, 7, True),
        ):
            with self.subTest(initial=initial, error=error):
                dlf = Dlf(replace(self.config.dlf, bits=4, acquisition=gains, output_shift=0))
                dlf.integral_code = initial
                with warnings.catch_warnings(record=True) as caught:
                    warnings.simplefilter("always")
                    update = dlf.start(BbpdDecision(0, 0, 0, 0, error > 0, False))
                    dlf.commit(update)
                self.assertEqual([w.category for w in caught], [RuntimeWarning] if overflow else [])
                self.assertEqual(update.overflow, overflow)
                self.assertEqual((dlf.integral_code, dlf.filter_word), (expected_i, expected_word))
                self.assertEqual(update.control_code, expected_word)

    def test_signed_output_wiring_and_dco_range(self):
        for shift, word, expected in ((-1, -3, -2), (-1, 3, 1), (0, 7, 7),
                                      (0, -8, -8), (1, 4, 8), (1, -5, -10)):
            with self.subTest(shift=shift, word=word):
                dlf = Dlf(replace(self.config.dlf, output_shift=shift))
                dlf.integral_code = word  # A zero ADC error holds this word at the PI output.
                dco = Dco(replace(self.config.dco, bits=4))
                dco.consume_edge(dco.next_edge())  # The t=0 edge precedes DLF_DONE.
                with warnings.catch_warnings(record=True) as caught:
                    warnings.simplefilter("always")
                    update = dlf.start(AdcResult(0, 0, 0, 64))
                    dlf.commit(update)
                    self.assertFalse(update.overflow)
                    self.assertEqual(caught, [])
                    dco.apply(update.time_s, update.control_code)
                self.assertEqual(len(caught), int(not -8 <= expected <= 7))
                if caught:
                    self.assertIs(caught[0].category, RuntimeWarning)
                    self.assertIn(f"DCO control_code={expected}", str(caught[0].message))
                self.assertEqual(dco.control_code, expected)
                self.assertEqual(dco.frequency_hz, dco.config.free_running_hz
                                 + expected * dco.config.gain_hz_per_code)

    def test_positive_integer_gains_fit_front_end_width(self):
        for mode, upper in (("acquisition", 32767), ("tracking", 512)):
            for field in ("kp", "ki"):
                for gain in (1, upper, -1, 0, upper + 1, 1.0, True):
                    with self.subTest(mode=mode, field=field, gain=gain):
                        gains = replace(getattr(self.config.dlf, mode), **{field: gain})
                        config = replace(self.config, dlf=replace(self.config.dlf, **{mode: gains}))
                        if type(gain) is int and 1 <= gain <= upper:
                            config.validate()
                        else:
                            with self.assertRaisesRegex(ValueError, f"dlf.{mode}.{field}"):
                                config.validate()
        # The same coefficient fits 7-bit SAR input but overflows with an eighth bit.
        gains = replace(self.config.dlf.tracking, kp=512)
        sar = replace(self.config.sar, bits=8, bit_delays_s=self.config.sar.bit_delays_s + (1e-12,))
        with self.assertRaisesRegex(ValueError, "dlf.tracking.kp"):
            replace(self.config, sar=sar, dlf=replace(self.config.dlf, tracking=gains)).validate()
        with self.assertRaisesRegex(ValueError, "dlf.bits"):
            replace(self.config, dlf=replace(self.config.dlf, bits=self.config.sar.bits - 1)).validate()

    def test_sar_requires_one_delay_per_configured_bit(self):
        sar = self.config.sar
        for bits in (sar.bits - 1, sar.bits + 1):
            with self.subTest(bits=bits), self.assertRaisesRegex(ValueError, "sar.bit_delays_s"):
                replace(self.config, sar=replace(sar, bits=bits)).validate()

    def test_mode_counts_a_fresh_sequence_after_dropout(self):
        mode = ModeController(replace(self.config.mode, in_zone_count_to_enter_tracking=2))
        for in_dead_zone, expected_mode in (
            (True, Mode.ACQUISITION),
            (False, Mode.ACQUISITION),
            (True, Mode.ACQUISITION),
            (True, Mode.TRACKING),
            (False, Mode.ACQUISITION),
            (True, Mode.ACQUISITION),
            (True, Mode.TRACKING),
        ):
            mode.update_mode(in_dead_zone)
            self.assertIs(mode.mode, expected_mode)


class SimulationTests(unittest.TestCase):
    def test_feedback_edge_during_tvc_reset_is_ignored(self):
        config = load_config()
        mode = replace(config.mode, start_in_acquisition=False)
        sar = replace(config.sar, bit_delays_s=(100e-12,) * config.sar.bits)
        config = replace(config, samples=2, mode=mode, sar=sar)
        # FB arrives 35 ps after ADC_DONE. Only the TVC recovery time gates this edge.
        with self.assertWarnsRegex(RuntimeWarning, "TVC ignored FB_EDGE.*during reset"):
            normal = simulate(config)
        shorter = simulate(replace(config, tvc=replace(config.tvc, reset_duration_s=20e-12)))
        self.assertEqual(sum(isinstance(e, TvcResult) for e in normal.events), 1)
        self.assertEqual(sum(isinstance(e, TvcResult) for e in shorter.events), 2)

    def test_lock_uses_the_final_run_of_consecutive_edge_pairs(self):
        # Synthetic FB arrivals in ns against REF edges at 0, 10, 20, 30, 40 ns.
        config = load_config()
        reference = replace(config.reference, frequency_hz=100e6)
        samples = simulate(replace(config, samples=5, reference=reference)).trace
        lock = replace(config.lock, window_ticks=2, time_tolerance_s=0.25e-9)
        for arrivals_ns, expected_start, expected_pp_ns, confirmed_ns in (
            ([0, 10.2, 19.9, 30, 40], 0, 0.3, 20),  # Confirming REF follows its FB.
            ([0, 10.1, 20.2, 30.1], 0, 0.2, 20),    # Late FB qualifies the pair; report the REF timestamp.
            ([0, 20, 30, 40], 2, 0, 40),            # Missing FB at 10 ns.
            ([0, 10, 15, 20, 30, 40], 2, 0, 40),    # Extra FB between good pairs.
            ([0, 10, 20, 31, 40], None, None, None),
            ([0, 10, 20, 30, 35], None, None, None),
            ([], None, None, None),
        ):
            with self.subTest(arrivals_ns=arrivals_ns):
                arrivals = [value * 1e-9 for value in arrivals_ns]
                metrics = analyze_lock(samples, arrivals, lock)
                expected_s = samples[expected_start].time_s if expected_start is not None else None
                self.assertEqual(metrics.final_stable_start_s, expected_s)
                self.assertEqual(metrics.locked_at_end, expected_start is not None)
                if expected_start is None:
                    self.assertIsNone(metrics.final_lock_confirmed_s)
                    self.assertIsNone(metrics.locked_mean_frequency_hz)
                    self.assertIsNone(metrics.locked_edge_error_pp_s)
                    self.assertIsNone(metrics.locked_frequency_pp_hz)
                else:
                    self.assertAlmostEqual(metrics.final_lock_confirmed_s, confirmed_ns * 1e-9, delta=1e-22)
                    first, last = samples[expected_start], samples[-1]
                    expected_hz = (last.out_phase_cycles - first.out_phase_cycles) / (last.time_s - first.time_s)
                    self.assertEqual(metrics.locked_mean_frequency_hz, expected_hz)
                    frequencies = [sample.out_hz for sample in samples[expected_start:]]
                    self.assertEqual(metrics.locked_frequency_pp_hz, max(frequencies) - min(frequencies))
                    self.assertAlmostEqual(metrics.locked_edge_error_pp_s, expected_pp_ns * 1e-9, delta=1e-22)

    def test_mode_transitions_and_measurement_ownership(self):
        config = load_config()
        dco = replace(config.dco, free_running_hz=1.0424e9, initial_phase_cycles=0.7)
        divider = replace(config.divider, initial_count=4)  # First DIV pulse on the fifth DCO edge.
        result = simulate(replace(config, dco=dco, divider=divider))
        self.assertTrue(result.metrics.locked_at_end)
        entry, loss, recovery = result.mode_transitions
        self.assertEqual([entry.mode, loss.mode, recovery.mode], [
            Mode.TRACKING, Mode.ACQUISITION, Mode.TRACKING,
        ])
        tvc_reference_indices = {
            event.reference_index
            for event in result.events if isinstance(event, TvcResult)
        }
        self.assertIn(loss.reference_index, tvc_reference_indices)
        coarse_reference_indices = range(loss.reference_index + 1, recovery.reference_index + 1)
        self.assertTrue(tvc_reference_indices.isdisjoint(coarse_reference_indices))
        self.assertIn(recovery.reference_index + 1, tvc_reference_indices)
        self.assertTrue(any(
            isinstance(event, BbpdDecision) and event.time_s > recovery.time_s
            for event in result.events
        ))
        # Include every in-zone BBPD comparison that qualified the loop for fine tracking.
        first_in_zone = entry.reference_index - config.mode.in_zone_count_to_enter_tracking + 1
        actual_sources = [
            (event.reference_index, event.source) for event in result.events
            if isinstance(event, ControlUpdate) and event.reference_index is not None
            and first_in_zone <= event.reference_index <= recovery.reference_index + 1
        ]
        expected_sources = [
            (index, "BBPD_DONE") for index in range(first_in_zone, entry.reference_index + 1)
        ] + [
            (index, "ADC_DONE") for index in range(entry.reference_index + 1, loss.reference_index + 1)
        ] + [
            (index, "BBPD_DONE") for index in coarse_reference_indices
        ] + [(recovery.reference_index + 1, "ADC_DONE")]
        self.assertEqual(actual_sources, expected_sources)

    def test_out_of_range_tvc_result_continues_to_adc(self):
        config = load_config()
        mode = replace(config.mode, start_in_acquisition=False)
        result = simulate(replace(config, mode=mode, samples=8))
        sample, = (event for event in result.events if isinstance(event, TvcResult))
        self.assertEqual(sample.reference_time_s, 0.0)
        self.assertEqual(sample.reference_index, 0)
        self.assertTrue(sample.out_of_range)
        self.assertEqual(sample.time_s, config.tvc.measurement_window_s)
        self.assertIsNone(sample.feedback_time_s)
        adc = next(event for event in result.events if isinstance(event, AdcResult))
        self.assertEqual(adc.reference_index, sample.reference_index)
        self.assertEqual(adc.signed_code, (1 << (config.sar.bits - 1)) - 1)
        self.assertTrue(result.trace[0].tracking)

    def test_logging_modes_have_identical_results(self):
        config = replace(load_config(), samples=256)
        full = simulate(config)
        transactions = simulate(config, event_log=EventLog.TRANSACTIONS)
        no_log = simulate(config, event_log=EventLog.NONE)
        self.assertGreater(len(full.events), len(transactions.events))
        self.assertTrue(transactions.events)
        self.assertEqual(no_log.events, [])
        for less_verbose in (transactions, no_log):
            self.assertEqual(less_verbose.trace, full.trace)
            self.assertEqual(less_verbose.metrics, full.metrics)
            self.assertEqual(less_verbose.mode_transitions, full.mode_transitions)

        with TemporaryDirectory() as temporary:
            path = Path(temporary)
            first = save_results(transactions, path)
            second = save_results(no_log, path)
            self.assertNotEqual(first, second)
            self.assertGreater((first / "events.jsonl").stat().st_size, 0)
            self.assertEqual((second / "events.jsonl").stat().st_size, 0)
            summary = json.loads((second / "summary.json").read_text())
            self.assertEqual(summary["files"], sorted(p.name for p in second.iterdir()))
            self.assertEqual(summary["event_log"], "none")

    def test_invalid_configuration_stops_before_simulation(self):
        with self.assertRaisesRegex(ValueError, "samples"):
            simulate(replace(load_config(), samples=1))
        config = load_config()
        for section, field, value in (("dlf", "bits", 0), ("dco", "bits", 1.5),
                                      ("dlf", "output_shift", False)):
            with self.subTest(section=section, field=field):
                block = replace(getattr(config, section), **{field: value})
                with self.assertRaisesRegex(ValueError, f"{section}.{field}"):
                    simulate(replace(config, **{section: block}))


if __name__ == "__main__":
    unittest.main()
