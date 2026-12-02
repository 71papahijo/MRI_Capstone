# Multiboard Noise Removal Experiment

## Overview

This experiment combines **multiboard MRI receiver acquisition** with **advanced EMI noise cancellation** using complex least-squares optimization. The system uses external reference channels to identify and remove environmental electromagnetic interference (EMI) from the main receiver signal.

## System Components

### 1. **Multiboard Acquisition** (`multiboard_noiseRemoval.py`)
   - Runs dual-board MRI receiver configuration
   - Board 0: IP 169.254.44.172, transmitter (TX0), master receiver (RX0), and EMI reference (RX1)
   - Board 1: IP 169.254.93.61, EMI reference (RX0)
   - Master and EMI references use the same synchronized RX window
   - Outputs raw receiver data from all channels

### 2. **Noise Cancellation Engine** (`noise_cancellation.py`)
   - **NoiseRemovalProcessor class** implements 5-step pipeline:
     1. **TX Pulse Estimation**: Extract calibration pulse from early data
     2. **FIR Filter Estimation**: Model TX coupling on each reference channel
     3. **TX Removal**: Subtract TX-induced signals from references
     4. **Coupling Weight Estimation**: Learn environmental noise transfer function
     5. **Noise Prediction & Removal**: Subtract predicted noise from master

### 3. **Visualization Framework**
   - 4 comprehensive display plots with before/after comparison
   - Time-domain and frequency-domain analysis
   - Filter characteristics and error metrics

## Mathematical Foundation

### Signal Model

**EMI Reference Channels:**
```
y_i(t) = (h_i * x)(t) + e_i(t) + η_i(t)
```
Where:
- x(t) = transmitted calibration pulse
- h_i(t) = TX-to-reference impulse response
- e_i(t) = environmental interference
- η_i(t) = receiver noise

**Master Receiver:**
```
y_0(t) = s_NMR(t) + n_0(t) + r_0(t)
```
Where:
- s_NMR(t) = desired NMR signal
- n_0(t) = environmental noise (target for removal)
- r_0(t) = TX-induced ringing

### Step 1: TX Synchronization

Estimate timing offset using cross-correlation:
```
τ̂_i = argmax |R_1i[ℓ]| * T_s
R_1i[ℓ] = Σ_n y_1^TX[n] * y_i^TX*[n+ℓ]
```

Estimate complex coupling coefficient:
```
ĉ_i = (x^H * y_i) / (x^H * x)
```

### Step 2: FIR Filter Estimation

Model: `y_i = X*h_i + ε_i`

Regularized least squares:
```
ĥ_i = (X^H*X + λ_h*I)^{-1} * X^H * y_i
```

Where X is the convolution matrix of the TX pulse.

### Step 3: TX Removal

Reconstruct TX-induced component:
```
ŷ_i^TX[n] = Σ_k ĥ_i[k] * x[n-k]
```

Remove from original:
```
ê_i[n] = y_i[n] - ŷ_i^TX[n]
```

### Step 4: Coupling Weight Estimation

Model: `n_0 ≈ w_1*ê_1 + w_2*ê_2 + w_3*ê_3 + u_0`

Regularized least squares:
```
ŵ = (E^H*E + λ_w*I)^{-1} * E^H * y_0
```

Where E is the matrix of cleaned reference signals.

### Step 5: Noise Removal

Predict noise:
```
n̂_0 = Σ_i ŵ_i * ê_i
```

Clean master signal:
```
ŝ_NMR = y_0 - n̂_0
```

## Configuration Parameters

| Parameter | Default | Purpose |
|-----------|---------|---------|
| `fir_filter_length` | 50 | Taps in TX impulse response model |
| `lambda_h` | 0.1 | Regularization for FIR estimation |
| `lambda_w` | 0.01 | Regularization for coupling weights |

## Usage

### Quick Start
```bash
python run_multiboard_noiseRemoval.py
```

### Direct Module Usage
```python
from multiboard_noiseRemoval import multiboard_noiseRemoval_experiment, plot_results

# Run experiment
results = multiboard_noiseRemoval_experiment()

# Display results
plot_results(results)
```

### Using Noise Cancellation Independently
```python
from noise_cancellation import NoiseRemovalProcessor

processor = NoiseRemovalProcessor(
    num_emi_refs=2,
    fir_filter_length=50,
    lambda_h=0.1,
    lambda_w=0.01
)

cleaned, predicted, removed, filters, weights = processor.remove_noise(
    emi_refs=[emi_1, emi_2],
    master_signal=master,
    tx_pulse=tx_pulse
)
```

## Output Files

### Display Plots
1. **multiboard_noiseRemoval_timeDomain.png**
   - EMI Reference 1 & 2 (raw channels)
   - Master RX before & after
   - Removed noise component

2. **multiboard_noiseRemoval_frequency.png**
   - Frequency domain comparison (before/after)
   - Noise spectrum
   - SNR metrics and improvement

3. **multiboard_noiseRemoval_filters.png**
   - FIR filter impulse responses
   - Coupling weight magnitudes and phases

4. **multiboard_noiseRemoval_errorAnalysis.png**
   - Residual error signal
   - Error distribution histogram
   - Cumulative power comparison
   - Statistical summary

## Performance Metrics

The system reports:
- **Power Reduction**: % of noise power removed from master
- **SNR Before/After**: Signal-to-noise ratio improvement
- **Coupling Weights**: Complex transfer functions from each reference
- **Filter Characteristics**: TX impulse response models

## Data Flow

```
┌─────────────────────────┐
│  Multiboard Experiment  │
│  (2 boards, 3 RX)       │
└────────────┬────────────┘
             │
             ├─→ EMI_1 ──────────┐
             │                   │
             ├─→ EMI_2 ──────────┼──→ FIR Filter Est. ──→ TX Removal
             │                   │
             └─→ Master ─────────┤
                                 └──→ Coupling Weights ──→ Predict & Remove
                                                              │
                                                              ↓
                                                      Cleaned Master Signal
                                                              │
                                                      Visualizations (4 plots)
```

## Signal Quality Metrics

### Before Noise Removal
- Raw master signal contains:
  - NMR signal (desired)
  - Environmental interference (coupled from EMI references)
  - TX-induced ringing (from calibration pulse)
  - Receiver noise

### After Noise Removal
- Cleaned signal contains:
  - NMR signal (enhanced)
  - Residual environmental noise (not predictable from references)
  - Receiver noise

### Improvement
- SNR improvement = (SNR_after - SNR_before) / SNR_before × 100%
- Power reduction = (Noise_power / Original_power) × 100%

## Advanced Features

### Regularization
- Prevents overfitting in FIR filter estimation
- Controls coupling weight estimation
- Adjustable via λ_h and λ_w parameters

### Complex Number Handling
- All signals and filters represented as complex
- Preserves amplitude and phase information
- Cross-channel phase relationships maintained

### Frequency Domain Analysis
- FFT-based spectral comparison
- Shows noise removal effectiveness across frequencies
- Identifies remaining interference

## Troubleshooting

### High Negative Power Reduction
- Indicates filter estimation instability
- Solution: Increase λ_h (regularization)

### Excessive Noise Removal (over-cancellation)
- Master signal reduced too aggressively
- Solution: Increase λ_w (reduce coupling weight magnitude)

### Poor SNR Improvement
- EMI references may not correlate well with master noise
- Verify reference channel placement and coupling

## Future Enhancements

1. **Adaptive Filtering**: Real-time weight updates during acquisition
2. **Multi-Reference Extension**: Support for 4+ external channels
3. **Nonlinear Cancellation**: Neural network-based noise prediction
4. **Frequency-Selective Filtering**: Target specific interference frequencies
5. **Real-time Streaming**: Process data as it arrives vs. batch mode

## References

The noise cancellation approach is based on:
- Complex least-squares optimization
- Multi-channel interference cancellation
- FIR filter modeling of TX coupling
- Reference-based noise estimation

Typical applications:
- MRI signal enhancement
- EMC testing
- Radar interference mitigation
- Biomedical signal processing

---

**Author**: MRI Capstone Project
**Last Updated**: 2024
**Version**: 1.0
