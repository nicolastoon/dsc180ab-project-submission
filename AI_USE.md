# AI Use and Human Contribution

Ricki:
In data preprocessing, I used OpenAI Codex to help set up the preprocessing notebook, suggest methods and references, and improve the report’s grammar and wording. I read the suggested sources to understand the parameters, then tested different settings and compared the images myself. I selected the 2024 method based on clearer organoid boundaries and more consistent background brightness. I also reviewed the 2023 trial and decided not to apply it to the full set. 
Prompts: 
1. These organoid images have uneven illumination. What preprocessing methods could I compare, and what are their tradeoffs?
2. What criteria should I use to judge whether illumination correction is good? Please suggest relevant papers or documentation.
3. Based on the methods I decide to choose, set up the notebook

Eric:
I used Gemini 4 Neon with Antigravity harness for all the code writing for this project. My development process was the following: 
1. I would state the feature or update that I would want to do and then ask for all the important information and research that would be related to the feature I was developing.
2. I would then ask it to use the /grill-me skill to generate a long-horizon plan Markdown file for that feature. I made sure that the plan was aligned with my vision of the project
3. I would then start a new conversation that uses the Markdown file as context to develop the smallest scope possible to implement and iterate on the feature from there. 

Amy: 
I used OpenAI ChatGPT to assist with debugging code, implementing image processing methods, and improving notebook formatting. I also used AI to research and clarify technical concepts related to image analysis and preprocessing. I tested the suggested code and evaluated its outputs myself.
Prompts:
1. why am I getting this error
2. so like was the augmentatino originally not restricted to the training data
3. so is watershed segmentation able to tell distance from froeground to background?
4. examples of contrast normalization techniques
5. how does flat field address it directly though
6. can you fix the formatting is sucks

Nicolas:
In data organization and exploratory analysis, I used Claude Code to extract the images from our source and write the EDA notebook.
Prompts:
1. Read the two pptx files in this directory. Extract and save the images from both files, naming each as <pptx-name>-<category>-<day>. Save only unique images: skip duplicates and images without a day label. Save them in a separate folder for each deck.
2. Can you create an ipynb where you organize the data and run EDA on the images in @pptx_images/? For organizing the data, create a dataframe with the filepath and where each image came from (a column for the pptx it came from, the group if it has one, and the day taken). Short, brief descriptions of the visualizations or code output would be nice. Also, address missingness: duplicate and unlabeled images were removed from the original dataset.

I also used Claude Code to help me generate report text and format it into LaTeX.
Prompts:

3. Using the EDA notebook and the U-Net model training results, can you help me with this report? I outlined what I want to talk about here.
   ```
   \section{Methodology}
   Talk about choosing model architecture, how we annotated
   
   Talk about the process of setting up AWS
   
   \section{Results}
   Talk about model test results (qualitative or quantitative)
   
   Talk about new features of the website/server
   
   \section{Discussion}
   Briefly talk about how the things we did help us/the lab
   
   Briefly talk about how we will build on these things next quarter (don't overlap too much with the project proposal)
   ```
   Please ask clarifying questions about design choices if you don't know. Ask as many as you can to get a clear picture. In addition, please brainstorm some similar topics that may be relevant to this report. Ask me about the topics, and I will approve them.
