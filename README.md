**Name:** Vivin Thiyagarajan  
**USC Email:** vthiyaga@usc.edu

## Brief Description of Embedding Architecture (Problem 2)

The text embedding system uses the following autoencoder architecture:

• **Bag-of-Words Input**: Converts ArXiv abstracts into normalized frequency vectors using the top 5,000 most common words \
• **Encoder-Decoder Structure**: 530 → 256 → 64 → 256 → 530 neurons with ReLU activations for hidden layers and Sigmoid for output \
• **Parameter Efficiency**: Stays well under the 2M parameter limit (~305K parameters) while maintaining good reconstruction quality \
• **Binary Cross-Entropy Loss**: Treats reconstruction as multi-label classification, enabling the model to learn meaningful text representations in the 64-dimensional bottleneck layer

