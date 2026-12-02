#!/usr/bin/env python3
"""
Single-file, two-Red-Pitaya coil experiment: decaying TX + EMI denoising.

Physical coil/channel arrangement (no water, no scanner):
    Controller board (board 0): TX0 -> X, RX0 -> X (MASTER), RX1 -> X (REF 1)
    Follower   board (board 1): RX0 -> Z (REF 2)

The transmitter *plays* an exponentially decaying 5 MHz carrier envelope.
This is a synthetic decay waveform, NOT a measured NMR/water relaxation signal.
The receiver signal is directly coupled TX plus EMI and receiver noise.

Usage:
    python single_coil_denoising.py --simulate     # offline test, default
    python single_coil_denoising.py --hardware     # live two-board acquisition

Only this script is required for the experiment code. Hardware acquisition
still uses your pre-existing marcos_client/multiExp.py and a running MaRCoS
server on each board. Requires numpy, scipy, matplotlib.

WARNING: Receive and transmit are enabled simultaneously in hardware mode.
Protect your RX inputs from excessive TX coupling. Use a properly isolated,
attenuated, low-power setup verified safe for all receivers before running.
"""

import argparse
from pathlib import Path
import sys

import numpy as np
from scipy import signal
import matplotlib.pyplot as plt
import matplotlib

# Use a noninteractive backend unless --show is requested (set in main).


CHANNELS = {
    "master": "Controller / board 0 / RX0 / X axis",
    "emi_1": "Controller / board 0 / RX1 / X axis",
    "emi_2": "Follower / board 1 / RX0 / Z axis",
}


def get_args():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--simulate", action="store_true", help="Use synthetic three-coil data (default)")
    mode.add_argument("--hardware", action="store_true", help="Acquire with your two Red Pitayas")
    parser.add_argument("--controller-ip", default="169.254.44.172")
    parser.add_argument("--follower-ip", default="169.254.93.61")
    parser.add_argument("--port", type=int, default=11111)
    parser.add_argument("--lo-mhz", type=float, default=5.0, help="TX/RX NCO carrier frequency in MHz")
    parser.add_argument("--rx-t-us", type=float, default=3.125, help="Receiver sample interval in microseconds")
    parser.add_argument("--rx-start-us", type=float, default=150.0)
    parser.add_argument("--rx-end-us", type=float, default=1400.0)
    parser.add_argument("--tx-start-us", type=float, default=450.0)
    parser.add_argument("--tx-duration-us", type=float, default=500.0)
    parser.add_argument("--tx-tau-us", type=float, default=125.0, help="Synthetic exponential decay time")
    parser.add_argument("--tx-step-us", type=float, default=3.125, help="Interval between TX envelope updates")
    parser.add_argument("--tx-amplitude", type=float, default=0.02, help="TX DAC envelope scale, 0 < amplitude <= 1")
    parser.add_argument("--rx-delay-us", type=float, default=0.0,
                        help="Offset for assumed first RX sample time to compensate RX latency")
    parser.add_argument("--guard-us", type=float, default=40.0,
                        help="Exclude this interval around TX from noise-only training/testing")
    parser.add_argument("--fir-taps", type=int, default=8, help="Number of FIR taps for TX subtraction in references")
    parser.add_argument("--lambda-h", type=float, default=0.01, help="Relative regularization for TX FIR estimate")
    parser.add_argument("--lambda-w", type=float, default=0.01, help="Relative regularization for EMI weights")
    parser.add_argument("--trig-delay", type=int, default=10)
    parser.add_argument("--trig-length", type=int, default=20000)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--out", type=Path, default=Path("coil_denoising_results"))
    parser.add_argument("--show", action="store_true", help="Open plot windows in addition to saving PNGs")
    return parser.parse_args()


def build_tx_events(args):
    """Make piecewise constant complex TX0 baseband values, with an explicit zero at the end."""
    tx_end = args.tx_start_us + args.tx_duration_us
    steps = np.arange(0.0, args.tx_duration_us, args.tx_step_us)
    times = args.tx_start_us + steps
    values = args.tx_amplitude * np.exp(-steps / args.tx_tau_us)
    times = np.r_[times, tx_end].astype(float)
    values = np.r_[values, 0.0].astype(np.complex128)
    return times, values


def tx_template_at_rx(rx_times_us, tx_times_us, tx_values, amplitude):
    """Rebuild the *scheduled* TX envelope at the nominal RX sample times.

    Normalize amplitude to 1 for numerically stable FIR fitting. The transfer
    coefficients absorb unknown coil coupling and receiver gain.
    """
    idx = np.searchsorted(tx_times_us, rx_times_us, side="right") - 1
    out = np.zeros(len(rx_times_us), dtype=np.complex128)
    valid = idx >= 0
    out[valid] = tx_values[np.clip(idx[valid], 0, len(tx_values) - 1)] / amplitude
    return out


def make_event_dict(args, tx_times, tx_values):
    rx_times = np.array([args.rx_start_us, args.rx_end_us])
    rx_enable = np.array([1, 0])
    return {
        0: {
            "tx0": (tx_times, tx_values),                      # Controller TX -> X
            "rx0_en": (rx_times, rx_enable),                  # Master RX0 -> X
            "rx1_en": (rx_times, rx_enable),                  # Reference RX1 -> X
        },
        1: {
            "rx0_en": (rx_times, rx_enable),                  # Follower RX0 -> Z
        },
    }


def load_multiexp():
    """Find the same external MaRCoS client used by the original scripts."""
    try:
        import multiExp
        return multiExp
    except ImportError:
        here = Path(__file__).resolve().parent
        candidates = (
            here / "marcos_client",
            here.parent / "marcos_client",
            Path.cwd() / "marcos_client",
        )
        for folder in candidates:
            if (folder / "multiExp.py").exists():
                sys.path.insert(0, str(folder))
                import multiExp
                return multiExp
    raise ImportError(
        "Cannot import multiExp. Keep your existing marcos_client directory "
        "next to this script, in its parent directory, or on PYTHONPATH."
    )


def run_hardware(args, event_dict):
    """Do not replace this with fake data: this calls your original multiExp API."""
    mEx = load_multiexp()
    print("\nConnecting to Red Pitayas and acquiring complex IQ data...")
    exp = mEx.MultiExperiment(
        boards={
            0: dict(ip=args.controller_ip, port=args.port, lo_freq=args.lo_mhz,
                    rx_t=args.rx_t_us, set_cic_shift=True),
            1: dict(ip=args.follower_ip, port=args.port, lo_freq=args.lo_mhz,
                    rx_t=args.rx_t_us, set_cic_shift=True),
        }
    )
    try:
        exp.add_flodict(event_dict)
        rxd, msgs = exp.run(args.trig_delay, args.trig_length)
    finally:
        # Match the original script; closing real board servers isn't intended.
        exp.close_server(only_if_sim=True)

    for msg in msgs if isinstance(msgs, (list, tuple)) else [msgs]:
        if msg:
            print(f"  MaRCoS: {msg}")
    data = {
        "master": np.asarray(rxd[0]["rx0"], dtype=np.complex128).ravel(),
        "emi_1": np.asarray(rxd[0]["rx1"], dtype=np.complex128).ravel(),
        "emi_2": np.asarray(rxd[1]["rx0"], dtype=np.complex128).ravel(),
    }
    return data, None


def colored_noise(rng, n, pole=0.88):
    z = (rng.standard_normal(n) + 1j * rng.standard_normal(n)) / np.sqrt(2)
    z = signal.lfilter([1], [1, -pole], z)
    return z / max(float(np.sqrt(np.mean(np.abs(z) ** 2))), 1e-12)


def simulate_data(args, tx_template):
    """Illustrative direct-coupling setup, not real NMR physics or water data."""
    rng = np.random.default_rng(args.seed)
    n = len(tx_template)
    t = np.arange(n) * args.rx_t_us * 1e-6

    # Two EMI components visible with different gains on the X and Z coils.
    emi_x = (0.095 * np.exp(2j * np.pi * 22e3 * t)
             + 0.036 * colored_noise(rng, n, 0.89))
    emi_z = (0.075 * np.exp(-2j * np.pi * 31e3 * t + 0.6j)
             + 0.033 * colored_noise(rng, n, 0.81))

    def receiver_noise(sd):
        return sd * (rng.standard_normal(n) + 1j * rng.standard_normal(n)) / np.sqrt(2)

    wanted = 0.37 * np.exp(0.30j) * tx_template  # master sees transmitted decay
    raw = {
        # Stronger TX coupling expected on the same-axis X reference.
        "master": wanted + 0.76 * emi_x + 0.54 * emi_z + receiver_noise(0.017),
        "emi_1": 0.64 * np.exp(-0.17j) * tx_template
                 + 1.00 * emi_x + 0.15 * emi_z + receiver_noise(0.012),
        # Orthogonal Z reference is modeled with weaker direct TX coupling.
        "emi_2": 0.14 * np.exp(0.40j) * tx_template
                 + 0.17 * emi_x + 1.00 * emi_z + receiver_noise(0.012),
    }
    return raw, wanted


def conv_matrix(x, taps):
    """Causal convolution matrix: (X @ h)[n] == sum_k h[k] * x[n-k]."""
    n = len(x)
    X = np.zeros((n, taps), dtype=np.complex128)
    for k in range(taps):
        if k < n:
            X[k:, k] = x[:n-k]
    return X


def ridge_fit(X, y, regularization, unpenalized_last=False):
    """Complex ridge least squares; reg is relative to the regressor powers."""
    G = X.conj().T @ X
    rhs = X.conj().T @ y
    n_penalized = G.shape[0] - int(unpenalized_last)
    scale = max(float(np.trace(G[:n_penalized, :n_penalized]).real / n_penalized), 1e-12)
    reg = np.zeros(G.shape[0])
    reg[:n_penalized] = regularization * scale
    return np.linalg.solve(G + np.diag(reg) + 1e-12 * np.eye(G.shape[0]), rhs)


class NoiseRemovalProcessor:
    """Adapted from the user's FIR TX-removal + complex-LS EMI subtraction."""

    def __init__(self, num_emi_refs=2, fir_filter_length=8, lambda_h=0.01, lambda_w=0.01):
        self.num_emi_refs = num_emi_refs
        self.fir_filter_length = fir_filter_length
        self.lambda_h = lambda_h
        self.lambda_w = lambda_w
        self.fir_filters = None
        self.coupling_weights = None
        self.tx_pulse = None

    def estimate_fir_filter(self, tx_pulse, emi_ref, tx_fit_mask):
        X = conv_matrix(tx_pulse, self.fir_filter_length)
        return ridge_fit(X[tx_fit_mask], emi_ref[tx_fit_mask], self.lambda_h)

    def remove_tx_coupling(self, tx_pulse, h, emi_ref):
        # Causal, same-index convolution; fftconvolve(..., mode='same')
        # shifts output and was not aligned with the original least-squares X.
        predicted_tx = signal.lfilter(h, [1.0], tx_pulse)
        return emi_ref - predicted_tx, predicted_tx

    def estimate_coupling_weights(self, cleaned_refs, master_signal, noise_train_mask):
        E = np.column_stack(cleaned_refs + [np.ones(len(master_signal), dtype=complex)])
        # Last term is an unpenalized complex baseline/intercept.
        return ridge_fit(E[noise_train_mask], master_signal[noise_train_mask],
                         self.lambda_w, unpenalized_last=True)

    def predict_noise(self, cleaned_refs, weights):
        E = np.column_stack(cleaned_refs)
        return E @ weights[:-1] + weights[-1]

    def remove_noise(self, emi_refs, master_signal, tx_pulse, tx_fit_mask, noise_train_mask):
        if len(emi_refs) != self.num_emi_refs:
            raise ValueError("Wrong number of EMI reference channels")
        if not np.any(tx_fit_mask):
            raise ValueError("No TX samples available for FIR estimation")
        if np.count_nonzero(noise_train_mask) < self.num_emi_refs + 8:
            raise ValueError("Not enough TX-off samples for complex noise-weight fitting")

        self.tx_pulse = tx_pulse
        self.fir_filters = []
        cleaned_refs = []
        predicted_tx_refs = []
        print("\nNoise removal (complex least squares):")
        for i, ref in enumerate(emi_refs):
            h = self.estimate_fir_filter(tx_pulse, ref, tx_fit_mask)
            clean_ref, ref_tx = self.remove_tx_coupling(tx_pulse, h, ref)
            self.fir_filters.append(h)
            cleaned_refs.append(clean_ref)
            predicted_tx_refs.append(ref_tx)
            print(f"  Reference {i+1}: estimated {len(h)}-tap TX transfer, |h| norm={np.linalg.norm(h):.4g}")

        self.coupling_weights = self.estimate_coupling_weights(cleaned_refs, master_signal, noise_train_mask)
        for i, w in enumerate(self.coupling_weights[:-1]):
            print(f"  Reference {i+1}: complex EMI weight={w.real:+.4f}{w.imag:+.4f}j")

        predicted_noise = self.predict_noise(cleaned_refs, self.coupling_weights)
        # IMPORTANT: do not take abs() before complex subtraction.
        cleaned_master = master_signal - predicted_noise
        removed_noise = predicted_noise
        return {
            "cleaned_master": cleaned_master,
            "predicted_noise": predicted_noise,
            "removed_noise": removed_noise,
            "fir_filters": self.fir_filters,
            "coupling_weights": self.coupling_weights,
            "cleaned_refs": cleaned_refs,
            "predicted_tx_refs": predicted_tx_refs,
        }


def rms(x):
    return float(np.sqrt(np.mean(np.abs(x) ** 2)))


def snr_db(truth, received):
    return 10.0 * np.log10((np.mean(np.abs(truth)**2) + 1e-20) /
                           (np.mean(np.abs(received - truth)**2) + 1e-20))


def show_results(args, rx_times, tx_template, data, results, masks, truth):
    if not args.show:
        import matplotlib
        matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    args.out.mkdir(parents=True, exist_ok=True)
    before = data["master"]
    after = results["cleaned_master"]
    removed = results["removed_noise"]
    tx_window = masks["active"]
    eval_mask = masks["post"]
    fs = 1.0 / (args.rx_t_us * 1e-6)

    # Original-style time-domain comparison, now with actual channel labels.
    fig, axes = plt.subplots(4, 1, figsize=(13, 11), sharex=True)
    fig.suptitle("Two-board coil experiment: transmitted decay + noise cancellation")
    axes[0].plot(rx_times, np.abs(tx_template), "k", label="Known TX decay (normalized)")
    axes[0].set_title("TX0 controller: X-axis exponential-decay envelope")
    axes[0].legend()
    axes[1].plot(rx_times, np.abs(data["emi_1"]), label="Controller RX1 / X axis")
    axes[1].plot(rx_times, np.abs(data["emi_2"]), label="Follower RX0 / Z axis", alpha=0.75)
    axes[1].set_title("Reference channels, raw magnitude")
    axes[1].legend()
    axes[2].plot(rx_times, np.abs(before), label="Master RX0 / X: before", alpha=0.7)
    axes[2].plot(rx_times, np.abs(after), label="Master RX0 / X: after", alpha=0.85)
    if truth is not None:
        axes[2].plot(rx_times, np.abs(truth), "k--", linewidth=1.5, label="Known simulated target")
    axes[2].set_title("Main receive coil: raw vs denoised")
    axes[2].legend()
    axes[3].plot(rx_times, np.abs(removed), label="Predicted EMI removed")
    axes[3].set_title("Predicted noise magnitude (complex subtraction)")
    axes[3].legend()
    for ax in axes:
        ax.set_ylabel("Amplitude (a.u.)")
        ax.grid(True, alpha=0.3)
        ax.axvspan(args.tx_start_us, args.tx_start_us + args.tx_duration_us,
                   alpha=0.08, color="gray")
    axes[-1].set_xlabel("Time (us, nominal RX timing)")
    fig.tight_layout()
    fig.savefig(args.out / "multiboard_noiseRemoval_timeDomain.png", dpi=140, bbox_inches="tight")

    # Correct complex FFT frequency axis; supports negative frequencies.
    fig2, axes2 = plt.subplots(2, 1, figsize=(12, 8), sharex=True)
    freq_khz = np.fft.fftshift(np.fft.fftfreq(len(before), d=1/fs)) / 1e3
    window = np.hanning(len(before))
    def spectrum(y):
        return 20*np.log10(np.maximum(np.abs(np.fft.fftshift(np.fft.fft(y*window))), 1e-12))
    axes2[0].plot(freq_khz, spectrum(before), label="Master before")
    axes2[0].plot(freq_khz, spectrum(after), label="Master after", alpha=0.9)
    axes2[0].set_title("Master complex-IQ spectra")
    axes2[0].legend()
    axes2[1].plot(freq_khz, spectrum(removed), label="Predicted EMI", color="tab:red")
    axes2[1].set_title("Removed noise spectrum")
    axes2[1].legend()
    for ax in axes2:
        ax.grid(True, alpha=0.3)
        ax.set_ylabel("FFT magnitude (dB, relative)")
    axes2[1].set_xlabel("Baseband frequency (kHz); carrier set to %.3f MHz" % args.lo_mhz)
    fig2.tight_layout()
    fig2.savefig(args.out / "multiboard_noiseRemoval_frequency.png", dpi=140, bbox_inches="tight")

    fig3, axes3 = plt.subplots(1, 2, figsize=(12, 4.5))
    for i, h in enumerate(results["fir_filters"]):
        axes3[0].plot(np.abs(h), marker="o", label=f"Reference {i+1}")
    axes3[0].set_title("TX leakage FIR magnitudes")
    axes3[0].set_xlabel("Tap index")
    axes3[0].set_ylabel("Coefficient magnitude")
    axes3[0].legend()
    w = results["coupling_weights"][:-1]
    axes3[1].bar(["RX1 X", "RX0 Z"], np.abs(w))
    axes3[1].set_title("EMI coupling weight magnitudes")
    axes3[1].set_ylabel("|weight|")
    for ax in axes3:
        ax.grid(True, alpha=0.3)
    fig3.tight_layout()
    fig3.savefig(args.out / "multiboard_noiseRemoval_filters.png", dpi=140, bbox_inches="tight")

    # Save full complex samples and fitting masks for offline inspection.
    np.savez_compressed(
        args.out / "coil_denoising_data.npz",
        time_us=rx_times,
        tx_template=tx_template,
        master_raw=before,
        master_cleaned=after,
        controller_rx1_x=data["emi_1"],
        follower_rx0_z=data["emi_2"],
        predicted_noise=removed,
        fir_filters=np.asarray(results["fir_filters"]),
        coupling_weights=results["coupling_weights"],
        tx_on_mask=tx_window,
        training_mask=masks["train"],
        validation_mask=eval_mask,
        simulated_truth=truth if truth is not None else np.array([], dtype=complex),
    )
    print(f"\nSaved plots and complex data to: {args.out.resolve()}")
    if args.show:
        plt.show()
    plt.close("all")


def main():
    args = get_args()
    if not (0 < args.tx_amplitude <= 1):
        raise ValueError("--tx-amplitude must satisfy 0 < amplitude <= 1")
    if any(v <= 0 for v in (args.rx_t_us, args.tx_duration_us, args.tx_tau_us, args.tx_step_us)):
        raise ValueError("All sample intervals, TX duration, and tau must be positive")
    if args.tx_start_us <= args.rx_start_us or args.tx_start_us + args.tx_duration_us >= args.rx_end_us:
        raise ValueError("The RX window must start before and finish after the TX decay")
    if args.fir_taps < 1 or args.lambda_h < 0 or args.lambda_w < 0 or args.guard_us < 0:
        raise ValueError("Bad FIR/regularization/guard settings")

    tx_times, tx_values = build_tx_events(args)
    event_dict = make_event_dict(args, tx_times, tx_values)

    print("=" * 68)
    print("COIL-ONLY EXPONENTIAL TX DECAY + MULTIBOARD EMI DENOISING")
    print("=" * 68)
    print("Controller TX0: X  -> simulates an exponential decay at %.3f MHz" % args.lo_mhz)
    for label, description in CHANNELS.items():
        print(f"  {label:7}: {description}")
    print("No water, no scanner, no true NMR relaxation measurement.")
    print(f"TX window {args.tx_start_us:g} .. {args.tx_start_us+args.tx_duration_us:g} us; "
          f"tau={args.tx_tau_us:g} us; envelope amplitude={args.tx_amplitude:g}")

    if args.hardware:
        print("\nHARDWARE MODE: TX and RX overlap. Confirm coil isolation and RX input protection.")
        raw, truth = run_hardware(args, event_dict)
    else:
        n = int(round((args.rx_end_us - args.rx_start_us) / args.rx_t_us))
        if n < 32:
            raise ValueError("RX window too short")
        sample_times = args.rx_start_us + np.arange(n) * args.rx_t_us + args.rx_delay_us
        template = tx_template_at_rx(sample_times, tx_times, tx_values, args.tx_amplitude)
        raw, truth = simulate_data(args, template)
        print("\nSIMULATION MODE: local synthetic receiver IQ data, no Red Pitaya connection.")

    lengths = [len(raw[key]) for key in ("master", "emi_1", "emi_2")]
    if min(lengths) < 32:
        raise RuntimeError(f"Too few receiver samples: {lengths}")
    if len(set(lengths)) != 1:
        print(f"WARNING: channel lengths differ {lengths}; truncating. Verify board timing/synchronization!")
    n = min(lengths)
    data = {k: raw[k][:n] for k in CHANNELS}
    if truth is not None:
        truth = truth[:n]
    sample_times = args.rx_start_us + np.arange(n) * args.rx_t_us + args.rx_delay_us
    template = tx_template_at_rx(sample_times, tx_times, tx_values, args.tx_amplitude)
    tx_end = args.tx_start_us + args.tx_duration_us
    tx_mask = (sample_times >= args.tx_start_us) & (sample_times < tx_end)
    training = sample_times < (args.tx_start_us - args.guard_us)
    validation = sample_times > (tx_end + args.guard_us)
    # Include a few potential RX samples after TX stops in the reference FIR fit.
    fit_tx = tx_mask | ((sample_times >= tx_end) &
                        (sample_times < tx_end + args.fir_taps * args.rx_t_us))
    if np.count_nonzero(training) < 16:
        raise RuntimeError("Not enough quiet pre-TX data. Move --rx-start-us earlier.")

    print(f"\nCollected {n} IQ samples per channel; "
          f"TX samples={tx_mask.sum()}, pre-TX fit={training.sum()}, "
          f"post-TX test={validation.sum()}")
    for k, description in CHANNELS.items():
        print(f"  {description}: RMS={rms(data[k]):.5f}")

    processor = NoiseRemovalProcessor(
        num_emi_refs=2,
        fir_filter_length=args.fir_taps,
        lambda_h=args.lambda_h,
        lambda_w=args.lambda_w,
    )
    results = processor.remove_noise(
        emi_refs=[data["emi_1"], data["emi_2"]],
        master_signal=data["master"],
        tx_pulse=template,
        tx_fit_mask=fit_tx,
        noise_train_mask=training,
    )
    print("\nQUALITY CHECK:")
    if np.any(validation):
        before_rms = rms(data["master"][validation])
        after_rms = rms(results["cleaned_master"][validation])
        reduction_db = 20*np.log10((before_rms + 1e-15) / (after_rms + 1e-15))
        print(f"  Held-out post-TX baseline RMS: {before_rms:.5f} -> {after_rms:.5f}")
        print(f"  Held-out noise RMS change: {reduction_db:+.2f} dB "
              "(positive = reduction, not signal SNR)")
    if truth is not None and np.any(tx_mask):
        before_snr = snr_db(truth[tx_mask], data["master"][tx_mask])
        after_snr = snr_db(truth[tx_mask], results["cleaned_master"][tx_mask])
        print(f"  SIMULATION ONLY, known-truth SNR during TX: "
              f"{before_snr:.2f} -> {after_snr:.2f} dB "
              f"(gain {after_snr-before_snr:+.2f} dB)")
    else:
        print("  Hardware: no known ground truth, so no claimed true SNR improvement.")
        print("  TX/RX latency may require --rx-delay-us calibration; check traces.")

    show_results(args, sample_times, template, data, results,
                 {"active": tx_mask, "train": training, "post": validation}, truth)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ImportError, KeyError, ValueError, RuntimeError) as exc:
        print(f"\nERROR: {exc}", file=sys.stderr)
        raise SystemExit(2)
