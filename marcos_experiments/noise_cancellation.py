"""
Noise Cancellation Module
Implements complex least-squares EMI noise removal using external reference channels.

Based on multi-channel EMI cancellation using complex least squares:
1. Estimate TX impulse response from each reference channel
2. Remove TX coupling to get environmental noise
3. Estimate linear coupling from reference channels to master
4. Subtract predicted noise from master signal
"""

import numpy as np
from scipy import signal
import warnings

warnings.filterwarnings('ignore')


class NoiseRemovalProcessor:
    """
    Multi-channel noise removal using complex least squares optimization.
    """
    
    def __init__(self, num_emi_refs, fir_filter_length=50, lambda_h=0.1, lambda_w=0.01):
        """
        Initialize noise removal processor.
        
        Parameters:
        -----------
        num_emi_refs : int
            Number of external EMI reference channels
        fir_filter_length : int
            Length of FIR filter for TX impulse response estimation
        lambda_h : float
            Regularization coefficient for FIR filter estimation
        lambda_w : float
            Regularization coefficient for coupling weight estimation
        """
        self.num_emi_refs = num_emi_refs
        self.fir_filter_length = fir_filter_length
        self.lambda_h = lambda_h
        self.lambda_w = lambda_w
        
        self.fir_filters = None
        self.coupling_weights = None
        self.tx_pulse = None
        
    def estimate_tx_pulse(self, emi_refs):
        """
        Estimate TX pulse from EMI reference channels during TX period.
        
        Parameters:
        -----------
        emi_refs : list of arrays
            EMI reference signals
            
        Returns:
        --------
        tx_pulse : array
            Estimated TX pulse
        """
        # Use first part of data where TX dominates (high SNR during TX period)
        early_portion = int(0.3 * len(emi_refs[0]))  # First 30% typically contains TX
        
        # Average across channels and normalize
        tx_estimate = np.zeros(early_portion, dtype=complex)
        for emi in emi_refs:
            tx_estimate += emi[:early_portion].astype(complex)
        
        tx_estimate /= len(emi_refs)
        
        # Peak detection and normalization
        peak_idx = np.argmax(np.abs(tx_estimate))
        tx_pulse = tx_estimate / (np.abs(tx_estimate[peak_idx]) + 1e-10)
        
        return tx_pulse
    
    def estimate_fir_filter(self, tx_pulse, emi_ref):
        """
        Estimate FIR filter using regularized least squares.
        
        y = X*h + e
        h = (X^H*X + lambda*I)^-1 * X^H * y
        
        Parameters:
        -----------
        tx_pulse : array
            Estimated TX pulse
        emi_ref : array
            EMI reference signal
            
        Returns:
        --------
        h : array
            FIR filter coefficients (complex)
        """
        # Build convolution matrix
        N = len(emi_ref)
        K = self.fir_filter_length
        
        X = np.zeros((N, K), dtype=complex)
        for n in range(N):
            for k in range(K):
                if n - k >= 0 and n - k < len(tx_pulse):
                    X[n, k] = tx_pulse[n - k]
        
        # Convert signal to complex if needed
        y = emi_ref.astype(complex)
        
        # Regularized least squares: (X^H*X + lambda*I)^-1 * X^H * y
        XH_X = X.conj().T @ X
        XH_y = X.conj().T @ y
        
        # Add regularization
        reg_matrix = XH_X + self.lambda_h * np.eye(K)
        
        try:
            h = np.linalg.solve(reg_matrix, XH_y)
        except np.linalg.LinAlgError:
            # Fallback to pseudo-inverse if singular
            h = np.linalg.pinv(reg_matrix) @ XH_y
        
        return h
    
    def remove_tx_coupling(self, tx_pulse, h, emi_ref):
        """
        Remove TX-induced coupling from EMI reference.
        
        Remove: y_tx = X*h (convolution of TX pulse with FIR filter)
        Residual: e = y - y_tx
        
        Parameters:
        -----------
        tx_pulse : array
            Estimated TX pulse
        h : array
            FIR filter coefficients
        emi_ref : array
            EMI reference signal
            
        Returns:
        --------
        residual : array
            Environmental noise (TX coupling removed)
        """
        # Convolve TX pulse with FIR filter
        y_tx = signal.fftconvolve(tx_pulse, h, mode='same')
        
        # Remove from original signal
        residual = emi_ref - y_tx
        
        return residual
    
    def estimate_coupling_weights(self, cleaned_refs, master_signal):
        """
        Estimate complex coupling weights from EMI references to master.
        
        master_noise = sum(w_i * e_i) + u
        w = (E^H*E + lambda*I)^-1 * E^H * y_0
        
        Parameters:
        -----------
        cleaned_refs : list of arrays
            Cleaned EMI reference signals (TX removed)
        master_signal : array
            Master RX signal
            
        Returns:
        --------
        w : array
            Complex coupling weights for each reference channel
        """
        # Build reference matrix E
        N = len(master_signal)
        num_refs = len(cleaned_refs)
        
        E = np.zeros((N, num_refs), dtype=complex)
        for i, ref in enumerate(cleaned_refs):
            E[:, i] = ref.astype(complex)
        
        # Convert master to complex
        y0 = master_signal.astype(complex)
        
        # Regularized least squares: (E^H*E + lambda*I)^-1 * E^H * y_0
        EH_E = E.conj().T @ E
        EH_y0 = E.conj().T @ y0
        
        # Add regularization
        reg_matrix = EH_E + self.lambda_w * np.eye(num_refs)
        
        try:
            w = np.linalg.solve(reg_matrix, EH_y0)
        except np.linalg.LinAlgError:
            # Fallback to pseudo-inverse
            w = np.linalg.pinv(reg_matrix) @ EH_y0
        
        return w
    
    def predict_noise(self, cleaned_refs, coupling_weights):
        """
        Predict environmental noise in master from cleaned references.
        
        n_predicted = sum(w_i * e_i)
        
        Parameters:
        -----------
        cleaned_refs : list of arrays
            Cleaned EMI reference signals
        coupling_weights : array
            Complex coupling weights
            
        Returns:
        --------
        predicted_noise : array
            Predicted noise in master channel
        """
        predicted_noise = np.zeros(len(cleaned_refs[0]), dtype=complex)
        
        for i, ref in enumerate(cleaned_refs):
            predicted_noise += coupling_weights[i] * ref.astype(complex)
        
        return predicted_noise
    
    def remove_noise(self, emi_refs, master_signal, tx_pulse=None):
        """
        Complete noise removal pipeline.
        
        Steps:
        1. Estimate TX pulse (if not provided)
        2. Estimate FIR filters for each EMI channel
        3. Remove TX coupling from each reference
        4. Estimate coupling weights
        5. Predict and remove noise from master
        
        Parameters:
        -----------
        emi_refs : list of arrays
            External EMI reference signals
        master_signal : array
            Master RX signal (target for noise removal)
        tx_pulse : array, optional
            TX calibration pulse. If None, estimated from data.
            
        Returns:
        --------
        cleaned_master : array
            Master signal with noise removed
        predicted_noise : array
            Estimated noise component removed
        removed_noise : array
            Actual removed component (may differ from prediction due to errors)
        fir_filters : list of arrays
            Estimated FIR filter coefficients
        coupling_weights : array
            Complex coupling weights
        """
        
        print("\nNoise Removal Pipeline:")
        print("-" * 60)
        
        # Step 1: Estimate TX pulse if not provided
        if tx_pulse is None:
            print("[Step 1] Estimating TX pulse from EMI references...")
            tx_pulse = self.estimate_tx_pulse(emi_refs)
            print(f"  TX pulse length: {len(tx_pulse)} samples")
        else:
            print("[Step 1] Using provided TX pulse")
        
        self.tx_pulse = tx_pulse
        
        # Step 2: Estimate FIR filters for each reference
        print("[Step 2] Estimating FIR filters for each EMI reference...")
        fir_filters = []
        for i, emi_ref in enumerate(emi_refs):
            print(f"  Channel {i+1}: Estimating FIR filter ({self.fir_filter_length} taps)...")
            h = self.estimate_fir_filter(tx_pulse, emi_ref)
            fir_filters.append(h)
            print(f"    Filter norm: {np.linalg.norm(h):.6f}")
        
        self.fir_filters = fir_filters
        
        # Step 3: Remove TX coupling from each reference
        print("[Step 3] Removing TX coupling from EMI references...")
        cleaned_refs = []
        for i, (emi_ref, h) in enumerate(zip(emi_refs, fir_filters)):
            print(f"  Channel {i+1}: Removing TX coupling...")
            residual = self.remove_tx_coupling(tx_pulse, h, emi_ref)
            cleaned_refs.append(residual)
            
            # Statistics
            original_power = np.mean(np.abs(emi_ref)**2)
            residual_power = np.mean(np.abs(residual)**2)
            reduction = (1 - residual_power / (original_power + 1e-10)) * 100
            print(f"    Power reduced by {reduction:.2f}% "
                  f"({original_power:.6f} -> {residual_power:.6f})")
        
        # Step 4: Estimate coupling weights
        print("[Step 4] Estimating environmental noise coupling weights...")
        coupling_weights = self.estimate_coupling_weights(cleaned_refs, master_signal)
        self.coupling_weights = coupling_weights
        
        for i, w in enumerate(coupling_weights):
            print(f"  Channel {i+1}: w = {w:.6f} (mag={np.abs(w):.6f}, phase={np.degrees(np.angle(w)):.2f}°)")
        
        # Step 5: Predict and remove noise
        print("[Step 5] Predicting and removing noise from master signal...")
        predicted_noise = self.predict_noise(cleaned_refs, coupling_weights)
        
        # Clip predicted noise to avoid complex artifacts
        predicted_noise = np.abs(predicted_noise)
        
        # Remove predicted noise from master
        cleaned_master = master_signal - predicted_noise
        removed_noise = predicted_noise
        
        # Statistics
        original_power = np.mean(np.abs(master_signal)**2)
        cleaned_power = np.mean(np.abs(cleaned_master)**2)
        noise_power = np.mean(np.abs(removed_noise)**2)
        noise_fraction = (noise_power / (original_power + 1e-10)) * 100
        
        print(f"  Original power: {original_power:.6f}")
        print(f"  Noise power: {noise_power:.6f} ({noise_fraction:.2f}%)")
        print(f"  Cleaned power: {cleaned_power:.6f}")
        
        print("-" * 60)
        print("Noise removal complete!\n")
        
        return cleaned_master, predicted_noise, removed_noise, fir_filters, coupling_weights


def demonstrate_noise_removal(emi_refs, master_signal, tx_pulse=None):
    """
    Quick demonstration of noise removal.
    
    Parameters:
    -----------
    emi_refs : list of arrays
        EMI reference signals
    master_signal : array
        Master RX signal
    tx_pulse : array, optional
        TX pulse
        
    Returns:
    --------
    results : dict
        Dictionary containing all results
    """
    processor = NoiseRemovalProcessor(
        num_emi_refs=len(emi_refs),
        fir_filter_length=50,
        lambda_h=0.1,
        lambda_w=0.01
    )
    
    cleaned, predicted, removed, filters, weights = processor.remove_noise(
        emi_refs, master_signal, tx_pulse
    )
    
    return {
        'cleaned_master': cleaned,
        'predicted_noise': predicted,
        'removed_noise': removed,
        'fir_filters': filters,
        'coupling_weights': weights,
        'processor': processor
    }


if __name__ == "__main__":
    # Example usage
    print("Noise Cancellation Module")
    print("=" * 60)
    print("This module implements complex least-squares noise removal")
    print("for multi-channel EMI cancellation using external references.")
    print("=" * 60)
    
    # Generate synthetic test data
    print("\nGenerating synthetic test data...")
    
    fs = 320e3  # 320 kHz sampling
    duration = 0.001  # 1 ms
    num_samples = int(fs * duration)
    t = np.arange(num_samples) / fs
    
    # TX pulse (100 kHz sine)
    tx_pulse = np.exp(2j * np.pi * 100e3 * t)
    
    # Environmental interference (combination of frequencies)
    env_noise = (0.3 * np.sin(2*np.pi*50e3*t) + 
                 0.2 * np.sin(2*np.pi*75e3*t) +
                 0.1 * np.sin(2*np.pi*120e3*t))
    
    # Reference signals (coupled TX + environmental noise)
    emi_1 = 0.5 * signal.fftconvolve(tx_pulse, np.array([1, 0.5, 0.2]), mode='same') + 0.4*env_noise + 0.1*np.random.randn(num_samples)
    emi_2 = 0.3 * signal.fftconvolve(tx_pulse, np.array([0.8, 0.4, 0.1]), mode='same') + 0.3*env_noise + 0.08*np.random.randn(num_samples)
    
    # Master signal (NMR signal + environmental noise + TX ringing)
    nmr_signal = 0.5 * np.exp(2j * np.pi * 110e3 * t)
    master = np.abs(nmr_signal + 0.6 * env_noise + 0.4*signal.fftconvolve(tx_pulse, np.array([0.6, 0.3, 0.1]), mode='same') + 0.1*np.random.randn(num_samples))
    
    # Apply noise removal
    results = demonstrate_noise_removal([emi_1, emi_2], master, tx_pulse)
    
    print("\nResults:")
    print(f"  Input shape: master={results['cleaned_master'].shape}")
    print(f"  Output shape: cleaned={results['cleaned_master'].shape}")
    print(f"  Noise removed: {np.mean(np.abs(results['removed_noise'])**2):.6f}")
