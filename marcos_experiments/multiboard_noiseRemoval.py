"""
Multiboard Noise Removal Experiment
Combines multiboard acquisition with EMI noise cancellation using complex least squares.
"""

import numpy as np
import matplotlib.pyplot as plt
import sys, os

sys.path.append(os.path.join(os.path.dirname(__file__), '..', 'marcos_client'))

import multiExp as mEx
from noise_cancellation import NoiseRemovalProcessor


def multiboard_noiseRemoval_experiment():
    """
    Run multiboard experiment and apply noise cancellation
    """
    print("=" * 80)
    print("MULTIBOARD NOISE REMOVAL EXPERIMENT")
    print("=" * 80)
    
    trig_delay = 10
    trig_length = 20000
    
    # Configure multiboard experiment
    exp = mEx.MultiExperiment(
        boards={
            0: dict(ip="169.254.44.172", port=11111, lo_freq=5, rx_t=3.125, set_cic_shift=True),
            1: dict(ip="169.254.93.61", port=11111, lo_freq=5, rx_t=3.125, set_cic_shift=True)
        }
    )

    # Event scheduling for TX and RX
    event_dict = {
        0: {
            "tx0": (np.array([450, 550]), np.array([1,0]),),
            "rx0_en": (np.array([400, 600]), np.array([1,0])),  # Master RX
            "rx1_en": (np.array([400, 600]), np.array([1, 0])),  # EMI reference 1
        },
        1: {
            "rx0_en": (np.array([400, 600]), np.array([1, 0])),  # EMI reference 2
            # "rx1_en": (np.array([800, 1000]), np.array([1, 0])),  # Master RX (EMI reference 3)
        }
    }

    exp.add_flodict(event_dict)
    
    print("\n[1/4] Running multiboard experiment...")
    rxd, msgs = exp.run(trig_delay, trig_length)
    exp.close_server(only_if_sim=True)
    
    print("[2/4] Experiment complete. Processing received data...\n")

    # Extract raw received data
    rx_data = {
        'master': np.abs(rxd[0]["rx0"]),     # Board 0 RX0
        'emi_1': np.abs(rxd[0]["rx1"]),      # Board 0 RX1
        'emi_2': np.abs(rxd[1]["rx0"]),      # Board 1 RX0
    }
    
    print("Raw Data Statistics:")
    for key, data in rx_data.items():
        print(f"  {key:12s}: {len(data):6d} samples, "
              f"mean={np.mean(np.abs(data)):10.4f}, "
              f"std={np.std(np.abs(data)):10.4f}")
    
    # Initialize noise removal processor
    print("\n[3/4] Initializing noise cancellation processor...")
    processor = NoiseRemovalProcessor(
        num_emi_refs=2,
        fir_filter_length=50,
        lambda_h=0.1,
        lambda_w=0.01
    )
    
    # Apply noise cancellation
    print("[4/4] Applying noise cancellation...\n")
    
    emi_cleaned, predicted_noise, removed_noise, fir_filters, coupling_weights = processor.remove_noise(
        emi_refs=[rx_data['emi_1'], rx_data['emi_2']],
        master_signal=rx_data['master'],
        tx_pulse=None  # Will estimate from data
    )
    
    # Prepare results
    results = {
        'raw_data': rx_data,
        'cleaned_master': emi_cleaned,
        'predicted_noise': predicted_noise,
        'removed_noise': removed_noise,
        'fir_filters': fir_filters,
        'coupling_weights': coupling_weights,
        'event_dict': event_dict,
        'rxd': rxd
    }
    
    return results


def plot_results(results):
    """
    Plot comprehensive results with before/after comparison
    """
    rx_data = results['raw_data']
    cleaned_master = results['cleaned_master']
    predicted_noise = results['predicted_noise']
    removed_noise = results['removed_noise']
    fir_filters = results['fir_filters']
    coupling_weights = results['coupling_weights']
    
    # Determine display range (focus on where we have all data)
    min_len = min(len(rx_data['master']), len(cleaned_master), len(predicted_noise))
    display_range = slice(0, min_len)
    
    # ========== FIGURE 1: Time-Domain Signals ==========
    fig, axes = plt.subplots(4, 1, figsize=(14, 10))
    fig.suptitle('Multiboard Noise Removal: Time-Domain Analysis', fontsize=14, fontweight='bold')
    
    # EMI Reference 1
    axes[0].plot(rx_data['emi_1'][display_range], label='EMI Reference 1', linewidth=1, alpha=0.8)
    axes[0].set_ylabel('Amplitude')
    axes[0].set_title('EMI Reference Channel 1')
    axes[0].grid(True, alpha=0.3)
    axes[0].legend()
    
    # EMI Reference 2
    axes[1].plot(rx_data['emi_2'][display_range], label='EMI Reference 2', linewidth=1, alpha=0.8, color='orange')
    axes[1].set_ylabel('Amplitude')
    axes[1].set_title('EMI Reference Channel 2')
    axes[1].grid(True, alpha=0.3)
    axes[1].legend()
    
    # Master RX - Before and After
    axes[2].plot(rx_data['master'][display_range], label='Master RX (Before)', linewidth=1.5, alpha=0.7)
    axes[2].plot(cleaned_master[display_range], label='Master RX (After)', linewidth=1.5, alpha=0.7, linestyle='--')
    axes[2].set_ylabel('Amplitude')
    axes[2].set_title('Master Receiver: Before & After Noise Removal')
    axes[2].grid(True, alpha=0.3)
    axes[2].legend()
    
    # Removed Noise Component
    axes[3].plot(removed_noise[display_range], label='Removed Noise', linewidth=1.5, alpha=0.8, color='red')
    axes[3].fill_between(np.arange(len(removed_noise[display_range])), 
                         removed_noise[display_range], alpha=0.3, color='red')
    axes[3].set_ylabel('Amplitude')
    axes[3].set_xlabel('Sample Index')
    axes[3].set_title('Estimated Noise Component (Removed from Master)')
    axes[3].grid(True, alpha=0.3)
    axes[3].legend()
    
    plt.tight_layout()
    plt.savefig('multiboard_noiseRemoval_timeDomain.png', dpi=120, bbox_inches='tight')
    print("✓ Saved: multiboard_noiseRemoval_timeDomain.png")
    
    # ========== FIGURE 2: Frequency Domain ==========
    fig, axes = plt.subplots(3, 1, figsize=(14, 9))
    fig.suptitle('Frequency Domain Analysis', fontsize=14, fontweight='bold')
    
    # FFT analysis
    fft_master = np.abs(np.fft.fft(rx_data['master'][display_range]))
    fft_cleaned = np.abs(np.fft.fft(cleaned_master[display_range]))
    fft_noise = np.abs(np.fft.fft(removed_noise[display_range]))
    
    freq_bins = np.fft.fftfreq(len(fft_master))
    pos_freq = freq_bins[:len(freq_bins)//2]
    
    # Master spectrum
    axes[0].semilogy(pos_freq, fft_master[:len(pos_freq)], label='Before', linewidth=1.5, alpha=0.7)
    axes[0].semilogy(pos_freq, fft_cleaned[:len(pos_freq)], label='After', linewidth=1.5, alpha=0.7, linestyle='--')
    axes[0].set_ylabel('Magnitude (log scale)')
    axes[0].set_title('Master RX Spectrum: Before vs After')
    axes[0].grid(True, alpha=0.3, which='both')
    axes[0].legend()
    
    # Noise spectrum
    axes[1].semilogy(pos_freq, fft_noise[:len(pos_freq)], linewidth=1.5, alpha=0.8, color='red')
    axes[1].set_ylabel('Magnitude (log scale)')
    axes[1].set_title('Removed Noise Spectrum')
    axes[1].grid(True, alpha=0.3, which='both')
    
    # SNR improvement
    snr_before = np.mean(rx_data['master'][display_range]**2) / (np.mean(removed_noise[display_range]**2) + 1e-10)
    snr_after = np.mean(cleaned_master[display_range]**2) / (np.mean((cleaned_master - rx_data['master'])[display_range]**2) + 1e-10)
    
    axes[2].text(0.5, 0.6, f'Signal Quality Metrics', ha='center', fontsize=12, fontweight='bold',
                 transform=axes[2].transAxes)
    axes[2].text(0.5, 0.45, f'SNR Before: {snr_before:.4f}', ha='center', fontsize=11,
                 transform=axes[2].transAxes, bbox=dict(boxstyle='round', facecolor='wheat', alpha=0.5))
    axes[2].text(0.5, 0.30, f'SNR After: {snr_after:.4f}', ha='center', fontsize=11,
                 transform=axes[2].transAxes, bbox=dict(boxstyle='round', facecolor='lightgreen', alpha=0.5))
    
    improvement = ((snr_after - snr_before) / (snr_before + 1e-10)) * 100
    axes[2].text(0.5, 0.15, f'SNR Improvement: {improvement:.2f}%', ha='center', fontsize=11,
                 transform=axes[2].transAxes, bbox=dict(boxstyle='round', facecolor='lightblue', alpha=0.5))
    axes[2].axis('off')
    
    plt.tight_layout()
    plt.savefig('multiboard_noiseRemoval_frequency.png', dpi=120, bbox_inches='tight')
    print("✓ Saved: multiboard_noiseRemoval_frequency.png")
    
    # ========== FIGURE 3: Filter Characteristics ==========
    if fir_filters is not None and len(fir_filters) > 0:
        fig, axes = plt.subplots(1, 2, figsize=(14, 5))
        fig.suptitle('FIR Filter Characteristics', fontsize=14, fontweight='bold')
        
        # Impulse responses
        for i, h in enumerate(fir_filters):
            axes[0].plot(np.abs(h), label=f'EMI Ref {i+1}', marker='o', markersize=4, linewidth=1.5)
        
        axes[0].set_xlabel('Filter Tap Index')
        axes[0].set_ylabel('Magnitude')
        axes[0].set_title('FIR Filter Impulse Responses (Magnitude)')
        axes[0].grid(True, alpha=0.3)
        axes[0].legend()
        
        # Coupling weights
        if coupling_weights is not None and len(coupling_weights) > 0:
            weights_mag = np.abs(coupling_weights)
            weights_phase = np.angle(coupling_weights)
            
            axes[1].bar(np.arange(len(coupling_weights)), weights_mag, alpha=0.7, color='steelblue')
            ax2 = axes[1].twinx()
            ax2.plot(np.arange(len(coupling_weights)), np.degrees(weights_phase), 'r^-', 
                    linewidth=2, markersize=8, label='Phase')
            
            axes[1].set_xlabel('EMI Reference Channel')
            axes[1].set_ylabel('Coupling Weight Magnitude', color='steelblue')
            ax2.set_ylabel('Phase (degrees)', color='red')
            axes[1].set_title('Environmental Noise Coupling Coefficients')
            axes[1].set_xticks(np.arange(len(coupling_weights)))
            axes[1].set_xticklabels([f'Ref {i+1}' for i in range(len(coupling_weights))])
            axes[1].grid(True, alpha=0.3, axis='y')
            ax2.legend(loc='upper right')
        
        plt.tight_layout()
        plt.savefig('multiboard_noiseRemoval_filters.png', dpi=120, bbox_inches='tight')
        print("✓ Saved: multiboard_noiseRemoval_filters.png")
    
    # ========== FIGURE 4: Error Analysis ==========
    fig, axes = plt.subplots(2, 2, figsize=(14, 9))
    fig.suptitle('Noise Removal Error Analysis', fontsize=14, fontweight='bold')
    
    # Residual signal
    residual = rx_data['master'][display_range] - cleaned_master[display_range]
    axes[0, 0].plot(residual, linewidth=1, alpha=0.8, color='purple')
    axes[0, 0].set_ylabel('Amplitude')
    axes[0, 0].set_title('Residual Error (Difference from Original)')
    axes[0, 0].grid(True, alpha=0.3)
    
    # Error distribution
    axes[0, 1].hist(residual, bins=50, alpha=0.7, color='purple', edgecolor='black')
    axes[0, 1].set_xlabel('Error Value')
    axes[0, 1].set_ylabel('Frequency')
    axes[0, 1].set_title('Error Distribution')
    axes[0, 1].grid(True, alpha=0.3, axis='y')
    
    # Comparison of power
    power_before = np.cumsum(rx_data['master'][display_range]**2)
    power_removed = np.cumsum(removed_noise[display_range]**2)
    power_after = np.cumsum(cleaned_master[display_range]**2)
    
    axes[1, 0].plot(power_before / power_before[-1], label='Original', linewidth=2, alpha=0.8)
    axes[1, 0].plot(power_removed / (power_removed[-1] + 1e-10), label='Removed Noise', linewidth=2, alpha=0.8)
    axes[1, 0].plot(power_after / power_after[-1], label='Cleaned', linewidth=2, alpha=0.8, linestyle='--')
    axes[1, 0].set_xlabel('Sample Index (normalized)')
    axes[1, 0].set_ylabel('Cumulative Power (normalized)')
    axes[1, 0].set_title('Cumulative Power Comparison')
    axes[1, 0].grid(True, alpha=0.3)
    axes[1, 0].legend()
    
    # Statistics table
    stats_text = f"""
    NOISE REMOVAL STATISTICS
    
    Original Signal:
      Mean: {np.mean(rx_data['master'][display_range]):.6f}
      Std Dev: {np.std(rx_data['master'][display_range]):.6f}
      Power: {np.mean(rx_data['master'][display_range]**2):.6f}
    
    Removed Noise:
      Mean: {np.mean(removed_noise[display_range]):.6f}
      Std Dev: {np.std(removed_noise[display_range]):.6f}
      Power: {np.mean(removed_noise[display_range]**2):.6f}
    
    Cleaned Signal:
      Mean: {np.mean(cleaned_master[display_range]):.6f}
      Std Dev: {np.std(cleaned_master[display_range]):.6f}
      Power: {np.mean(cleaned_master[display_range]**2):.6f}
    
    Noise Reduction:
      Power Removed: {(np.mean(removed_noise[display_range]**2) / np.mean(rx_data['master'][display_range]**2)) * 100:.2f}%
    """
    
    axes[1, 1].text(0.05, 0.95, stats_text, transform=axes[1, 1].transAxes,
                   fontsize=10, verticalalignment='top', family='monospace',
                   bbox=dict(boxstyle='round', facecolor='wheat', alpha=0.8))
    axes[1, 1].axis('off')
    
    plt.tight_layout()
    plt.savefig('multiboard_noiseRemoval_errorAnalysis.png', dpi=120, bbox_inches='tight')
    print("✓ Saved: multiboard_noiseRemoval_errorAnalysis.png")
    
    print("\n" + "=" * 80)
    print("SUMMARY")
    print("=" * 80)
    print(f"Total samples processed: {min_len}")
    print(f"Power reduction: {(np.mean(removed_noise[display_range]**2) / np.mean(rx_data['master'][display_range]**2)) * 100:.2f}%")
    print(f"SNR Improvement: {improvement:.2f}%")
    print("=" * 80)
    
    plt.show()


if __name__ == "__main__":
    # Run the experiment
    results = multiboard_noiseRemoval_experiment()
    
    # Plot all results
    plot_results(results)
