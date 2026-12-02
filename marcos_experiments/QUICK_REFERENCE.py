"""
QUICK REFERENCE - Multiboard Noise Removal System
==================================================

FILES CREATED:
1. multiboard_noiseRemoval.py    - Main experiment runner with visualization
2. noise_cancellation.py         - Core noise removal engine
3. run_multiboard_noiseRemoval.py - Entry point script
4. MULTIBOARD_NOISE_REMOVAL_README.md - Full documentation
5. THIS_QUICK_REFERENCE.txt      - Quick start guide

WHAT EACH FILE DOES:
====================

multiboard_noiseRemoval.py
  - Runs the dual-board MRI receiver experiment
  - Acquires data from 2 boards with 3 receiver channels
  - Calls the noise cancellation engine
  - Generates 4 comprehensive display plots
  - Shows before/after comparison

noise_cancellation.py
  - NoiseRemovalProcessor class (main engine)
  - 5-step pipeline:
    1. Estimate TX pulse from early data
    2. Estimate FIR filters (TX coupling model)
    3. Remove TX coupling from references
    4. Learn environmental noise transfer function
    5. Predict and remove noise from master
  - Can be used independently with any signals

run_multiboard_noiseRemoval.py
  - Simple entry point
  - Handles imports and error checking
  - Runs full pipeline and displays results

QUICK START:
============

Option 1 - Full Experiment (requires hardware):
  python run_multiboard_noiseRemoval.py

Option 2 - Test with Synthetic Data:
  python noise_cancellation.py
  (Generates test signals and runs noise removal)

Option 3 - Use in Your Own Code:
  from multiboard_noiseRemoval import multiboard_noiseRemoval_experiment, plot_results
  results = multiboard_noiseRemoval_experiment()
  plot_results(results)

UNDERSTANDING THE OUTPUT:
=========================

4 PNG Plots Generated:

1. multiboard_noiseRemoval_timeDomain.png
   - TOP: EMI Reference 1 (raw external channel 1)
   - SECOND: EMI Reference 2 (raw external channel 2)
   - THIRD: Master RX before (blue) vs after (orange dashed)
   - BOTTOM: Removed noise component

2. multiboard_noiseRemoval_frequency.png
   - TOP: Master spectrum before/after (log scale)
   - MIDDLE: Noise spectrum removed
   - BOTTOM: SNR improvement metrics

3. multiboard_noiseRemoval_filters.png
   - LEFT: FIR filter impulse responses for each EMI channel
   - RIGHT: Coupling weight magnitudes and phases

4. multiboard_noiseRemoval_errorAnalysis.png
   - TOP-LEFT: Residual error after noise removal
   - TOP-RIGHT: Error distribution histogram
   - BOTTOM-LEFT: Cumulative power comparison
   - BOTTOM-RIGHT: Statistical summary table

CONSOLE OUTPUT INTERPRETATION:
==============================

When you run the experiment, you will see:

[1/4] Running multiboard experiment...
  - Acquiring data from hardware

[2/4] Experiment complete. Processing received data...
  - Shows raw data statistics:
    - Number of samples per channel
    - Mean amplitude
    - Standard deviation

[3/4] Initializing noise cancellation processor...
  - Creating the noise removal engine

[4/4] Applying noise cancellation...

Noise Removal Pipeline:
  [Step 1] Estimating TX pulse...
    - Extracts calibration pulse from early data
  
  [Step 2] Estimating FIR filters...
    - For each EMI reference:
      Filter norm: magnitude of estimated impulse response
  
  [Step 3] Removing TX coupling...
    - For each EMI reference:
      Power reduced by X% - success indicator
      (Negative = added noise, increase lambda_h)
  
  [Step 4] Estimating coupling weights...
    - For each reference to master coupling:
      w = magnitude + phase (in degrees)
  
  [Step 5] Predicting and removing noise...
    - Original power: total power in master
    - Noise power: amount removed (as percentage of total)
    - Cleaned power: remaining power

KEY METRICS:
============

SNR Improvement = (SNR_after - SNR_before) / SNR_before x 100%
  - Positive = better (noise was removed)
  - Negative = worse (noise was added)
  - 20-50% improvement = good

Power Reduction = Noise_power / Original_power x 100%
  - Tells you what percentage of signal was interference
  - Typical range: 10-40%

Coupling Weights:
  - Magnitude: how strongly each EMI reference couples to master
  - Phase: relative delay/phase shift in coupling
  - Typically: phase near 0 or 180 degrees

CUSTOMIZATION:
==============

Modify parameters in multiboard_noiseRemoval_experiment():

  processor = NoiseRemovalProcessor(
      num_emi_refs=2,              # Number of external channels
      fir_filter_length=50,        # Increase for longer TX ringing
      lambda_h=0.1,                # Increase if negative power reduction
      lambda_w=0.01                # Decrease to trust references more
  )

num_emi_refs:
  - Typically 2-3 for MRI
  - More references = better noise prediction

fir_filter_length:
  - 50 taps = standard (good for most systems)
  - Increase if TX ringing is long
  - Decrease for faster computation

lambda_h (regularization for FIR):
  - 0.1 = default (balanced)
  - Increase (0.5-1.0) if getting negative power reduction
  - Decrease (0.01-0.05) if references are very clean

lambda_w (regularization for coupling):
  - 0.01 = default (fairly trusting)
  - Increase (0.1-0.5) to be more conservative
  - Decrease (0.001-0.005) to aggressively remove noise

TROUBLESHOOTING:
================

Problem: "Power reduced by -200%"
  Cause: Filter estimation is unstable
  Solution: Increase lambda_h to 0.5 or higher

Problem: SNR didn't improve
  Cause: EMI references do not correlate with master noise
  Solution: 
    - Check reference channel placement
    - Verify they capture the interference
    - Might need different reference configuration

Problem: Too much signal removed (over-cancellation)
  Cause: Coupling weights are too large
  Solution: Increase lambda_w to 0.1 or higher

Problem: ImportError when running
  Cause: Missing packages
  Solution: pip install numpy scipy matplotlib

WHAT'S HAPPENING MATHEMATICALLY:
=================================

The system solves this problem:

Given:
  - EMI reference signals: e_1, e_2, ...
  - Master signal: y_0 = s_NMR + n_0 + noise
  
Find:
  - Transfer function weights: w_1, w_2, ...
  - That predict the noise: n-hat_0 = w_1*e_1 + w_2*e_2 + ...
  
Minimize:
  - ||y_0 - n-hat_0 - s_NMR||^2

Result:
  - Cleaned signal: s-hat_NMR = y_0 - n-hat_0
  - Removes predictable interference
  - Preserves unpredictable signal

TYPICAL PERFORMANCE:
====================

Good System:
  - Power reduction: 15-40%
  - SNR improvement: 20-50%
  - Coupling weights: magnitude 0.1-0.5
  - Minimal residual error

Poor System:
  - Power reduction: <5%
  - SNR improvement: <10%
  - Coupling weights: near zero
  - Large residual error

Perfect System (theoretical):
  - Power reduction: 100% (all noise removed)
  - SNR improvement: infinite
  - Residual error: only NMR signal

NEXT STEPS:
===========

1. Run the experiment:
   python run_multiboard_noiseRemoval.py

2. Check the 4 PNG files generated

3. Examine the console output for key metrics

4. If needed, adjust lambda_h and lambda_w parameters

5. Re-run to optimize for your system

6. Use cleaned data for further analysis

---

For detailed documentation, see: MULTIBOARD_NOISE_REMOVAL_README.md
"""

if __name__ == '__main__':
    import sys
    sys.stdout.reconfigure(encoding='utf-8', errors='ignore')
    print(__doc__)
