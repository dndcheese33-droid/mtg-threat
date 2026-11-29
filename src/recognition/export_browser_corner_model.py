"""Allow the trained convolutional ONNX model to accept two browser resolutions."""

import argparse
from hashlib import sha256
from pathlib import Path

import onnx


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    model = onnx.load(args.source)
    for tensor, axes in ((model.graph.input[0], ("height","width")),
                         (model.graph.output[0], ("rows","columns"))):
        if len(tensor.type.tensor_type.shape.dim) != 4:
            raise ValueError("Expected a convolutional NCHW tensor")
        for axis, name in enumerate(axes, 2):
            tensor.type.tensor_type.shape.dim[axis].dim_param = name
    onnx.checker.check_model(model)
    onnx.save(model, args.output)
    print(f"{args.output.name} {args.output.stat().st_size} bytes SHA-256 {sha256(args.output.read_bytes()).hexdigest()}")


if __name__ == "__main__":
    main()
