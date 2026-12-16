import platform
import sys
import torch

print("OS:", platform.platform())
print("Architecture:", platform.machine())
print("Python:", sys.version)
print("PyTorch:", torch.__version__)
print("CPU threads:", torch.get_num_threads())
print("CUDA:", torch.cuda.is_available())
print("MPS built:", torch.backends.mps.is_built())
print("MPS available:", torch.backends.mps.is_available())
print("CPU tensor test:", (torch.ones(2) + 1).tolist())
if torch.backends.mps.is_available():
    try:
        print("MPS tensor test:", (torch.ones(2, device="mps") + 1).cpu().tolist())
    except RuntimeError as exc:
        print("MPS test failed:", exc)
print("TripoSR default: CPU")
