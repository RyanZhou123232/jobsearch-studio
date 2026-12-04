module.exports = ({config}) => {
  if (process.env.EXPO_PUBLIC_HOSTED_DEMO !== "1") return config;
  return {
    ...config,
    web: {...config.web, output: "single"},
    experiments: {...config.experiments, baseUrl: "/jobsearch-studio/mobile"},
  };
};
