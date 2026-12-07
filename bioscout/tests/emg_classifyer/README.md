# EMG classifier – single file

Labels each EMG channel in one `emg.mot` as **good**, **usable** or **bad**
(after Akhundov et al. 2019).

## Needs
Python with `numpy`, `scipy`, `pandas`, `matplotlib`, and either bioscout
installed or `classifyer.py` in this folder.

## Run
```bash
python run_single_emg.py path/to/emg.mot
```
Options: `--channels "-"` (only channels whose name matches) · `--out folder`

## Output (next to the file)
- `emg_quality.csv` – label, SNR and reasons per channel
- `emg_quality_signals.png` – every channel's signal, coloured by label

Works best on raw EMG at ≥1 kHz.
