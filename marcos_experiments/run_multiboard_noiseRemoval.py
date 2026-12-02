#!/usr/bin/env python3
"""
Main script to run multiboard experiment with noise removal
and display all results
"""

import sys
import os

sys.path.append(os.path.join(os.path.dirname(__file__), '..', 'marcos_client'))

try:
    # import multiExp as mEx
    from multiboard_noiseRemoval import multiboard_noiseRemoval_experiment, plot_results
    
    if __name__ == "__main__":
        print("\n" + "=" * 80)
        print("MULTIBOARD NOISE REMOVAL EXPERIMENT - FULL PIPELINE")
        print("=" * 80 + "\n")
        
        # Run the experiment
        results = multiboard_noiseRemoval_experiment()
        
        # Generate all plots
        print("\nGenerating comprehensive visualization plots...")
        plot_results(results)
        
        print("\nExperiment complete!")
        print("Generated files:")
        print("  - multiboard_noiseRemoval_timeDomain.png")
        print("  - multiboard_noiseRemoval_frequency.png")
        print("  - multiboard_noiseRemoval_filters.png")
        print("  - multiboard_noiseRemoval_errorAnalysis.png")
        
except ImportError as e:
    print(f"Error: Missing module - {e}")
    print("\nPlease ensure you are in the correct directory and have the required modules:")
    print("  - multiExp (from marcos_client)")
    print("  - multiboard_noiseRemoval")
    print("  - noise_cancellation")
    sys.exit(1)
except Exception as e:
    print(f"Error running experiment: {e}")
    import traceback
    traceback.print_exc()
    sys.exit(1)
