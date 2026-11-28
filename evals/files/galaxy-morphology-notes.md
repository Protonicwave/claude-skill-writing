# Project notes: galaxy morphology classifier

Goal: predict Galaxy Zoo DECaLS vote fractions (smooth or featured, bar, spiral arm count, bulge size) from 424 x 424 pixel grz cutouts.

Data: about 92,000 galaxies with at least 30 volunteer votes each, split 80/10/10 by sky region so that neighbouring galaxies do not leak between splits.

Current model: ResNet-50 pretrained on ImageNet, fine-tuned for 40 epochs with a Dirichlet-multinomial loss on the vote counts. Test loss 1.94; smooth-or-featured accuracy 92.1% on galaxies with a confident majority.

Compute: one A100 for up to 48 hours per run, booked through the department cluster.

Supervisor meeting, 24 November: asked whether transformers would beat the ResNet, and whether it is worth the compute before the March deadline.
